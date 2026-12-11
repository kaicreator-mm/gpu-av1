// Separate 32-slot ABI: fuse exact dense validation and native cost packing.
// Immutable domain/profile copies, existing coefficient planner and rate sum.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "gav1/rate.h"
#include <algorithm>
#include <array>
#include <cstring>
#include <memory>
extern "C" gav1_status d01_coeff_cost32(int,const int32_t*,const int16_t*,const gav1_rate_profile*,gav1_coeff_cost_result*);
namespace {
struct Domain {int size,length;std::array<int32_t,32> scan;std::array<int,1024> ord;};
constexpr char dn[]="d01.cost32.domain.v1",pn[]="d01.cost32.profile.v1";
PyObject* fail(const char* s){PyErr_SetString(PyExc_ValueError,s);return nullptr;}
void release_domain(PyObject* p){delete static_cast<Domain*>(PyCapsule_GetPointer(p,dn));}
void release_profile(PyObject* p){delete static_cast<gav1_rate_profile*>(PyCapsule_GetPointer(p,pn));}
PyObject* domain(PyObject*,PyObject* args){
    int n;PyObject* scan;
    if(!PyArg_ParseTuple(args,"iO",&n,&scan))return nullptr;
    if((n!=16&&n!=32&&n!=64)||!PyTuple_CheckExact(scan)||PyTuple_GET_SIZE(scan)!=32)return fail("cost32 domain");
    auto d=std::make_unique<Domain>();d->size=n;d->length=std::min(n,32)*std::min(n,32);d->ord.fill(-1);
    for(int i=0;i<32;++i){
        auto* x=PyTuple_GET_ITEM(scan,i);if(!PyLong_CheckExact(x))return fail("cost32 scan type");
        long p=PyLong_AsLong(x);if(PyErr_Occurred())return nullptr;
        if(p<0||p>=d->length||d->ord[p]>=0||(i==0&&p!=0))return fail("cost32 scan identity");
        d->scan[i]=int32_t(p);d->ord[p]=i;
    }
    auto* c=PyCapsule_New(d.get(),dn,release_domain);if(c)d.release();return c;
}
PyObject* profile(PyObject*,PyObject* args){
    Py_buffer b{};
    if(!PyArg_ParseTuple(args,"y*",&b))return nullptr;
    auto p=std::make_unique<gav1_rate_profile>();bool ok=b.len==sizeof(*p);
    if(ok)std::memcpy(p.get(),b.buf,sizeof(*p));
    PyBuffer_Release(&b);
    if(!ok||!p->width_count||p->width_count>GAV1_RATE_TABLE_MAX||p->skip>9||p->sign>2||p->inter>1)return fail("cost32 profile");
    // Every populated CDF row is validated before retaining an immutable copy.
    for(auto& row:p->entry)for(auto e:row){
        if(!e.count){if(e.offset)return fail("cost32 empty entry");continue;}
        if(e.count<2||e.count>32||e.offset>p->width_count||e.count>p->width_count-e.offset)return fail("cost32 entry");
        unsigned sum=0;for(unsigned i=0;i<e.count;++i){auto w=p->widths[e.offset+i];if(!w||w>32768)return fail("cost32 width");sum+=w;}
        if(sum!=32768)return fail("cost32 distribution");
    }
    auto* c=PyCapsule_New(p.get(),pn,release_profile);if(c)p.release();return c;
}
PyObject* cost(PyObject*,PyObject* args){
    PyObject *v,*dc,*pc;
    if(!PyArg_ParseTuple(args,"OOO",&v,&dc,&pc))return nullptr;
    auto* d=static_cast<Domain*>(PyCapsule_GetPointer(dc,dn));if(!d)return nullptr;
    auto* p=static_cast<gav1_rate_profile*>(PyCapsule_GetPointer(pc,pn));if(!p)return nullptr;
    if((!PyList_CheckExact(v)&&!PyTuple_CheckExact(v))||PySequence_Fast_GET_SIZE(v)!=d->length)return fail("cost32 coefficient extent");
    std::array<int16_t,32> q{};auto** items=PySequence_Fast_ITEMS(v);
    for(int i=0;i<d->length;++i){
        if(!PyLong_CheckExact(items[i]))return fail("cost32 coefficient type");
        long x=PyLong_AsLong(items[i]);if(PyErr_Occurred()){PyErr_Clear();return fail("cost32 coefficient overflow");}
        if(!x)continue;
        int k=d->ord[i],cap=k==0?1023:255;if(k<0||x< -cap||x>cap)return fail("cost32 coefficient bound");
        q[k]=int16_t(x);
    }
    gav1_coeff_cost_result z{};
    if(d01_coeff_cost32(d->size,d->scan.data(),q.data(),p,&z)!=GAV1_OK)return fail("cost32 native cost");
    return Py_BuildValue("(diii)",z.bits,int(z.symbols),int(z.cul),int(z.dc));
}
PyMethodDef methods[]={{"domain",domain,METH_VARARGS,nullptr},{"profile",profile,METH_VARARGS,nullptr},{"cost",cost,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_d01_expanded_cost",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__d01_expanded_cost(){return PyModule_Create(&module);}
