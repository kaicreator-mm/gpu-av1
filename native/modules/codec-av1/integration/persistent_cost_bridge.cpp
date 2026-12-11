// CPython boundary for the existing gav1 coefficient and rate ABI.
// Dense validation and packing are fused with native cost; no new RDO rules.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "gav1/rate.h"
#include <algorithm>
#include <array>
#include <cstring>
namespace {
PyObject* fail(const char* s){PyErr_SetString(PyExc_ValueError,s);return nullptr;}
bool pack(PyObject* dense,int n,gav1_sparse_coeff& q){
    if(n!=16&&n!=32&&n!=64)return false;
    if(!PyList_CheckExact(dense)&&!PyTuple_CheckExact(dense))return false;
    const int stride=std::min(n,32),length=stride*stride;
    if(PySequence_Fast_GET_SIZE(dense)!=length)return false;
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    std::array<int,1024> ord;ord.fill(-1);
    for(int i=0;i<16;i++)ord[scan[i]/32*stride+scan[i]%32]=i;
    q={};q.tx_size=uint16_t(n);
    auto items=PySequence_Fast_ITEMS(dense);
    for(int i=0;i<length;i++){
        if(!PyLong_CheckExact(items[i]))return false;
        long v=PyLong_AsLong(items[i]);
        if(PyErr_Occurred()){PyErr_Clear();return false;}
        if(!v)continue;
        const int k=ord[i];
        if(k<0||v<-(k?63:1023)||v>(k?63:1023))return false;
        q.scan[k]=int16_t(v);q.eob=std::max(q.eob,uint16_t(k+1));
    }
    return true;
}
PyObject* cost(PyObject*,PyObject* args){
    PyObject* dense;int n;Py_buffer profile{};
    if(!PyArg_ParseTuple(args,"Oiy*",&dense,&n,&profile))return nullptr;
    gav1_rate_profile p{};bool ok=profile.len==sizeof(p);
    if(ok)std::memcpy(&p,profile.buf,sizeof(p));
    PyBuffer_Release(&profile);
    gav1_sparse_coeff q{};gav1_coeff_cost_result z{};
    if(!ok||!pack(dense,n,q)||gav1_coeff_cost(&q,&p,&z)!=GAV1_OK)return fail("native bridge cost");
    return Py_BuildValue("(diii)",z.bits,int(z.symbols),int(z.cul),int(z.dc));
}
PyObject* rows(PyObject*,PyObject* args){
    PyObject* dense;int n,skip,sign,inter;
    if(!PyArg_ParseTuple(args,"Oiiii",&dense,&n,&skip,&sign,&inter))return nullptr;
    gav1_sparse_coeff q{};std::array<gav1_coeff_row,GAV1_COEFF_ROWS_MAX> out{};
    size_t written=0;uint8_t cul=0,dc=0;
    if(!pack(dense,n,q)||gav1_coeff_plan(&q,skip,sign,inter,out.data(),out.size(),&written,&cul,&dc)!=GAV1_OK)return fail("native bridge rows");
    auto* list=PyList_New(Py_ssize_t(written));if(!list)return nullptr;
    for(size_t i=0;i<written;i++){
        const auto& r=out[i];auto* v=Py_BuildValue("(iiiiii)",r.field,r.symbol,r.context,r.ordinal,r.position,r.level);
        if(!v){Py_DECREF(list);return nullptr;}PyList_SET_ITEM(list,Py_ssize_t(i),v);
    }
    return Py_BuildValue("(Nii)",list,int(cul),int(dc));
}
PyObject* validate(PyObject*,PyObject* args){
    PyObject* dense;int n;
    if(!PyArg_ParseTuple(args,"Oi",&dense,&n))return nullptr;
    gav1_sparse_coeff q{};
    if(!pack(dense,n,q)){PyErr_SetString(PyExc_RuntimeError,"native coefficient validation");return nullptr;}
    Py_RETURN_NONE;
}
PyMethodDef methods[]={{"cost",cost,METH_VARARGS,nullptr},{"rows",rows,METH_VARARGS,nullptr},{"validate_coeff",validate,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_d01_cost_bridge",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__d01_cost_bridge(){return PyModule_Create(&module);}
