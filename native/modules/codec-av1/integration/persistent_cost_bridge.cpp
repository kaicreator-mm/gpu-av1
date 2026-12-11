// CPython boundary for the existing gav1 coefficient and rate ABI.
// Dense validation and packing are fused with native cost; no new RDO rules.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include "gav1/rate.h"
#include <algorithm>
#include <array>
#include <cstring>
#include <cmath>
#include <tuple>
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

// Exactly the plain three-plane Cartesian RDO order. No pruning, no
// reassociation, no FMA, no replacement of Python's stable first tie.
struct RD {PyObject* obj{};PyObject* key{};double bits{};long long sse{};bool nz{};};
bool read_rd(PyObject* obj,RD& a){
    if(!PyDict_CheckExact(obj))return false;
    auto* b=PyDict_GetItemString(obj,"bits");auto* e=PyDict_GetItemString(obj,"sse");
    auto* n=PyDict_GetItemString(obj,"nonzero");auto* k=PyDict_GetItemString(obj,"key");
    if(!b||!e||!n||!k||!PyFloat_CheckExact(b)||!PyLong_CheckExact(e)||!PyBool_Check(n)||!PyTuple_CheckExact(k)||PyTuple_GET_SIZE(k)!=16)return false;
    for(int i=0;i<16;i++)if(!PyLong_CheckExact(PyTuple_GET_ITEM(k,i)))return false;
    a={obj,k,PyFloat_AS_DOUBLE(b),PyLong_AsLongLong(e),n==Py_True};
    return !PyErr_Occurred()&&std::isfinite(a.bits)&&a.bits>=0&&a.sse>=0&&a.sse<=4096LL*65025;
}
double sum3(double a,double b,double c){
    double hi=0,lo=0;
    for(double x:{a,b,c}){
        double t=hi+x;
        lo+=std::abs(hi)>=std::abs(x)?(hi-t)+x:(x-t)+hi;
        hi=t;
    }
    return lo!=0.0&&std::isfinite(lo)?hi+lo:hi;
}
PyObject* rd_choose(PyObject*,PyObject* args){
    PyObject* groups;double coded,skip,lambda;
    if(!PyArg_ParseTuple(args,"Oddd",&groups,&coded,&skip,&lambda))return nullptr;
    if(!PyList_CheckExact(groups)||PyList_GET_SIZE(groups)!=3||!std::isfinite(coded)||coded<0||!std::isfinite(skip)||skip<0||!std::isfinite(lambda)||lambda<0)return fail("native RD scope");
    std::array<std::array<RD,4>,3> g{};std::array<int,3> counts{};
    for(int p=0;p<3;p++){
        auto* group=PyList_GET_ITEM(groups,p);
        if(!PyList_CheckExact(group)||PyList_GET_SIZE(group)<1||PyList_GET_SIZE(group)>4)return fail("native RD group");
        counts[p]=int(PyList_GET_SIZE(group));
        for(int i=0;i<counts[p];i++)if(!read_rd(PyList_GET_ITEM(group,i),g[p][i]))return PyErr_Occurred()?nullptr:fail("native RD candidate");
    }
    std::array<const RD*,3> best{};std::tuple<double,double,long long> rank{};
    for(int i=0;i<counts[0];i++)for(int j=0;j<counts[1];j++)for(int k=0;k<counts[2];k++){
        std::array<const RD*,3> x{&g[0][i],&g[1][j],&g[2][k]};
        const bool nz=x[0]->nz||x[1]->nz||x[2]->nz;
        const double bits=nz?coded+sum3(x[0]->bits,x[1]->bits,x[2]->bits):skip;
        const long long sse=x[0]->sse+x[1]->sse+x[2]->sse;
        volatile double scaled=lambda*bits;
        const auto r=std::make_tuple(double(sse)+scaled,bits,sse);
        bool take=!best[0]||r<rank;
        if(best[0]&&r==rank){
            for(int p=0;p<3;p++){
                int eq=PyObject_RichCompareBool(x[p]->key,best[p]->key,Py_EQ);
                if(eq<0)return nullptr;
                if(eq)continue;
                int lt=PyObject_RichCompareBool(x[p]->key,best[p]->key,Py_LT);
                if(lt<0)return nullptr;
                take=lt!=0;break;
            }
        }
        if(take){best=x;rank=r;}
    }
    return Py_BuildValue("(OOO)",best[0]->obj,best[1]->obj,best[2]->obj);
}

// Build the original anchor/short/full portfolio without dense comparisons.
PyObject* portfolio(PyObject*,PyObject* args){
    PyObject* full;int n,q;
    if(!PyArg_ParseTuple(args,"Oii",&full,&n,&q))return nullptr;
    gav1_sparse_coeff sparse{};
    if(!pack(full,n,sparse)||sparse.scan[0]!=q||!PyList_CheckExact(full))return fail("native portfolio domain");
    const int stride=std::min(n,32),length=stride*stride;
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    auto* anchor=PyList_New(length);auto* vectors=PyList_New(0);
    if(!anchor||!vectors){Py_XDECREF(anchor);Py_XDECREF(vectors);return nullptr;}
    auto* zero=PyLong_FromLong(0);
    if(!zero){Py_DECREF(anchor);Py_DECREF(vectors);return nullptr;}
    for(int i=0;i<length;i++)PyList_SET_ITEM(anchor,i,Py_NewRef(zero));
    PyList_SetItem(anchor,0,Py_NewRef(PyList_GET_ITEM(full,0)));
    bool has_short=false,has_tail=false;
    for(int i=1;i<16;i++)if(sparse.scan[i]){if(i<5)has_short=true;else has_tail=true;}
    if(has_short){
        auto* shortv=PyList_New(length);
        if(!shortv){Py_DECREF(zero);Py_DECREF(anchor);Py_DECREF(vectors);return nullptr;}
        for(int i=0;i<length;i++)PyList_SET_ITEM(shortv,i,Py_NewRef(zero));
        for(int i=0;i<5;i++){int pos=scan[i]/32*stride+scan[i]%32;PyList_SetItem(shortv,pos,Py_NewRef(PyList_GET_ITEM(full,pos)));}
        if(PyList_Append(vectors,shortv)<0){Py_DECREF(shortv);Py_DECREF(zero);Py_DECREF(anchor);Py_DECREF(vectors);return nullptr;}
        Py_DECREF(shortv);
    }
    Py_DECREF(zero);
    if(has_tail&&PyList_Append(vectors,full)<0){Py_DECREF(anchor);Py_DECREF(vectors);return nullptr;}
    return Py_BuildValue("(NN)",anchor,vectors);
}
PyMethodDef methods[]={{"cost",cost,METH_VARARGS,nullptr},{"rows",rows,METH_VARARGS,nullptr},{"validate_coeff",validate,METH_VARARGS,nullptr},{"rd_choose",rd_choose,METH_VARARGS,nullptr},{"portfolio",portfolio,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_d01_cost_bridge",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
}
PyMODINIT_FUNC PyInit__d01_cost_bridge(){return PyModule_Create(&module);}
