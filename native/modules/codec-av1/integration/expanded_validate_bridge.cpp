// Distinct CPython ABI. Canonical scan is supplied by the pinned Python
// specification reader, copied into a bounded capsule, never borrowed.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <array>
#include <algorithm>
#include <memory>
namespace {
struct Domain {int size,length,prefix,cap;std::array<int,1024> ord;};
constexpr char name[]="d01.expanded32.domain.v1";
PyObject* fail(const char* s){PyErr_SetString(PyExc_ValueError,s);return nullptr;}
void release(PyObject* c){delete static_cast<Domain*>(PyCapsule_GetPointer(c,name));}
PyObject* domain(PyObject*,PyObject* args){
    int n,cap;PyObject* scan;
    if(!PyArg_ParseTuple(args,"iOi",&n,&scan,&cap))return nullptr;
    if((n!=16&&n!=32&&n!=64)||!PyTuple_CheckExact(scan)||(cap!=63&&cap!=255))return fail("expanded domain");
    int len=std::min(n,32)*std::min(n,32),k=int(PyTuple_GET_SIZE(scan));
    if(k!=16&&k!=32)return fail("expanded prefix");
    auto d=std::make_unique<Domain>();d->size=n;d->length=len;d->prefix=k;d->cap=cap;d->ord.fill(-1);
    for(int i=0;i<k;++i){
        auto* x=PyTuple_GET_ITEM(scan,i);if(!PyLong_CheckExact(x))return fail("expanded scan type");
        long p=PyLong_AsLong(x);if(PyErr_Occurred())return nullptr;
        if(p<0||p>=len||d->ord[p]>=0||(i==0&&p!=0))return fail("expanded scan identity");
        d->ord[p]=i;
    }
    auto* c=PyCapsule_New(d.get(),name,release);if(c)d.release();return c;
}
PyObject* validate(PyObject*,PyObject* args){
    PyObject *v,*capsule;
    if(!PyArg_ParseTuple(args,"OO",&v,&capsule))return nullptr;
    auto* d=static_cast<Domain*>(PyCapsule_GetPointer(capsule,name));if(!d)return nullptr;
    if((!PyList_CheckExact(v)&&!PyTuple_CheckExact(v))||PySequence_Fast_GET_SIZE(v)!=d->length)return fail("expanded coefficient domain");
    auto** a=PySequence_Fast_ITEMS(v);
    for(int i=0;i<d->length;++i){
        if(!PyLong_CheckExact(a[i]))return fail("expanded coefficient type");
        long q=PyLong_AsLong(a[i]);if(PyErr_Occurred()){PyErr_Clear();return fail("expanded coefficient overflow");}
        if(q==0)continue;
        int k=d->ord[i],cap=k==0?1023:d->cap;
        if(k<0||q< -cap||q>cap)return fail("expanded coefficient bound");
    }
    Py_RETURN_NONE;
}
PyMethodDef methods[]={{"domain",domain,METH_VARARGS,nullptr},{"validate",validate,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_d01_expanded_validate",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__d01_expanded_validate(){return PyModule_Create(&module);}
