// Exact CPython tuple validation for existing sparse16 AC wave preparation.
// No new numerical policy, scheduler, layout, GPU context or launch ABI.
#include <Python.h>
#include <array>
#include <cstddef>

namespace {
constexpr std::array<int,16> scan32{0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
constexpr auto mask(int size) {
    std::array<unsigned char,1024> m{};
    for (auto p : scan32) {
        if (size==16) p=(p/32)*16+p%32;
        m[static_cast<std::size_t>(p)]=1;
    }
    return m;
}
constexpr auto mask16=mask(16), mask32=mask(32);
PyObject* fail(const char* msg) {
    PyErr_Clear();
    PyErr_SetString(PyExc_RuntimeError,msg);
    return nullptr;
}
PyObject* validate(PyObject*, PyObject* args) {
    PyObject* coeff=nullptr; PyObject* size_obj=nullptr;
    if (!PyArg_UnpackTuple(args,"validate",2,2,&coeff,&size_obj)) return nullptr;
    if (!PyLong_CheckExact(size_obj)) return fail("scan size");
    const long size=PyLong_AsLong(size_obj);
    if (size!=16 && size!=32 && size!=64) return fail("scan size");
    const Py_ssize_t length=size==16?256:1024;
    if (!PyTuple_CheckExact(coeff) || PyTuple_GET_SIZE(coeff)!=length) return fail("coefficient shape/type");
    const auto& m=size==16?mask16:mask32;
    // Use pointer equality only as a fast zero case; non-interned exact
    // integers take the normal value check. No bool, subclass or float accepted.
    PyObject* zero=PyLong_FromLong(0);
    if (!zero) return nullptr;
    for (Py_ssize_t i=0;i<length;++i) {
        PyObject* v=PyTuple_GET_ITEM(coeff,i);
        if (v==zero) continue;
        if (!PyLong_CheckExact(v)) { Py_DECREF(zero); return fail("coefficient shape/type"); }
        int overflow=0; const long n=PyLong_AsLongAndOverflow(v,&overflow);
        if (overflow || PyErr_Occurred()) { Py_DECREF(zero); return fail("coefficient magnitude/outside scan"); }
        if (!m[static_cast<std::size_t>(i)] && n!=0) { Py_DECREF(zero); return fail("outside scan prefix"); }
        const long bound=i==0?1023:63;
        if (n < -bound || n > bound) { Py_DECREF(zero); return fail(i==0?"DC magnitude cap":"AC magnitude cap"); }
    }
    Py_DECREF(zero);
    Py_RETURN_NONE;
}
PyMethodDef methods[]={{"validate",validate,METH_VARARGS,"Validate exact sparse16 tuple."},{nullptr,nullptr,0,nullptr}};
PyModuleDef mod={PyModuleDef_HEAD_INIT,"_r8_sparse_validate",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__r8_sparse_validate() { return PyModule_Create(&mod); }
