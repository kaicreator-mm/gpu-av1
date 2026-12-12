// Exact byte residual mean threshold for the inherited DC candidate bisect.
// CPU scalar/AVX2, no change to quantizer, tie order, projection or device ABI.
#include <Python.h>
#include <immintrin.h>
#include <cstdint>
#include <cstddef>
namespace {
using Sum=int(*)(const uint8_t*,const uint8_t*,int);
int scalar(const uint8_t* a,const uint8_t* b,int n) {
    int d=0;for(int i=0;i<n;++i)d+=int(a[i])-int(b[i]);return d;
}
[[gnu::target("avx2")]] int avx2(const uint8_t* a,const uint8_t* b,int n) {
    auto z=_mm256_setzero_si256(),acc=z;
    for(int i=0;i<n;i+=32){
        auto x=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(a+i));
        auto y=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));
        acc=_mm256_add_epi64(acc,_mm256_sub_epi64(_mm256_sad_epu8(x,z),_mm256_sad_epu8(y,z)));
    }
    alignas(32) int64_t v[4];_mm256_store_si256(reinterpret_cast<__m256i*>(v),acc);
    return int(v[0]+v[1]+v[2]+v[3]);
}
bool has_avx2(){__builtin_cpu_init();return __builtin_cpu_supports("avx2");}
PyObject* run(PyObject* args,Sum fn) {
    PyObject *a,*b;
    if(!PyArg_UnpackTuple(args,"threshold",2,2,&a,&b))return nullptr;
    if(!PyBytes_CheckExact(a)||!PyBytes_CheckExact(b)){PyErr_SetString(PyExc_ValueError,"byte block identity");return nullptr;}
    auto n=PyBytes_GET_SIZE(a);
    if((n!=256&&n!=1024&&n!=4096)||PyBytes_GET_SIZE(b)!=n){PyErr_SetString(PyExc_ValueError,"byte block extent");return nullptr;}
    int d=fn(reinterpret_cast<const uint8_t*>(PyBytes_AS_STRING(a)),reinterpret_cast<const uint8_t*>(PyBytes_AS_STRING(b)),int(n));
    // ceil(d/n). C++ truncates toward zero, hence exact for negative d.
    return PyLong_FromLong(d>0?(d+int(n)-1)/int(n):d/int(n));
}
PyObject* plain(PyObject*,PyObject* args){return run(args,scalar);}
PyObject* simd(PyObject*,PyObject* args){
    if(!has_avx2()){PyErr_SetString(PyExc_RuntimeError,"AVX2 unavailable");return nullptr;}
    return run(args,avx2);
}
PyObject* available(PyObject*,PyObject*){return PyBool_FromLong(has_avx2());}
PyMethodDef methods[]={{"scalar",plain,METH_VARARGS,nullptr},{"avx2",simd,METH_VARARGS,nullptr},{"has_avx2",available,METH_NOARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_r8_dc_threshold",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__r8_dc_threshold(){return PyModule_Create(&module);}
