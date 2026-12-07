// CPython extension: bounded AV1 coefficient symbol plan, independent of CDF values.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <algorithm>
#include <array>
#include <cstdlib>
#include <vector>
namespace {
enum Field {Zero,Type,Eob,Extra,ExtraBit,BaseEob,Base,Br,DcSign,Sign,GolombLength,GolombData};
constexpr int scan32[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
constexpr int offset[5][5]={{0,1,6,6,21},{1,6,6,21,21},{6,6,21,21,21},{6,21,21,21,21},{21,21,21,21,21}};
struct Row {int field,symbol,context,ordinal,position,level;};
PyObject* fail(const char* s){PyErr_SetString(PyExc_RuntimeError,s);return nullptr;}
PyObject* plan(PyObject*,PyObject* args){
    PyObject* coeff;int size,skip,signctx,inter;
    if(!PyArg_ParseTuple(args,"Oiiii",&coeff,&size,&skip,&signctx,&inter))return nullptr;
    if((size!=16&&size!=32&&size!=64)||skip<0||skip>9||signctx<0||signctx>2||(inter!=0&&inter!=1))return fail("coefficient plan profile");
    if(!PyList_CheckExact(coeff)&&!PyTuple_CheckExact(coeff))return fail("coefficient plan sequence");
    int stride=std::min(size,32),length=stride*stride;
    if(PySequence_Fast_GET_SIZE(coeff)!=length)return fail("coefficient shape/type");
    std::array<int,1024> q{},quant{},ordinal;ordinal.fill(-1);
    int scan[16],eob=0;
    for(int i=0;i<16;i++){scan[i]=scan32[i]/32*stride+scan32[i]%32;ordinal[scan[i]]=i;}
    PyObject** items=PySequence_Fast_ITEMS(coeff);
    for(int i=0;i<length;i++){
        if(!PyLong_CheckExact(items[i]))return fail("coefficient shape/type");
        long v=PyLong_AsLong(items[i]);if(PyErr_Occurred()){PyErr_Clear();return fail("coefficient magnitude cap");}
        if(v==0)continue;
        if(ordinal[i]<0)return fail("outside scan prefix");
        int cap=i==0?1023:63;if(v<-cap||v>cap)return fail("coefficient magnitude cap");
        q[i]=int(v);eob=std::max(eob,ordinal[i]+1);
    }
    std::vector<Row> rows;rows.reserve(128);
    auto emit=[&](int f,int s,int c=0,int o=-1,int p=-1,int l=-1){rows.push_back({f,s,c,o,p,l});};
    emit(Zero,eob==0,skip);int cul=0,dc=0;
    if(eob){
        if(inter)emit(Type,1,3);
        int pt=eob;
        if(eob>=2){pt=1;for(int x=eob-1;x;x>>=1)++pt;}
        emit(Eob,pt-1,pt-1);
        int base=pt<2?pt:(1<<(pt-2))+1,shift=std::max(-1,pt-3);
        if(shift>=0){
            int rem=eob-base;emit(Extra,(rem>>shift)&1,pt-3);
            for(int i=1;i<std::max(0,pt-2);i++){int sh=std::max(0,pt-2)-1-i;emit(ExtraBit,(rem>>sh)&1,sh);}
        }
        auto neighbor=[&](int row,int col,int dy,int dx,int cap){
            int r=row+dy,c=col+dx;return r<stride&&c<stride?std::min(quant[r*stride+c],cap):0;
        };
        for(int i=eob-1;i>=0;i--){
            int pos=scan[i],mag=std::abs(q[pos]),row=pos/stride,col=pos%stride,level;
            if(i==eob-1){
                int ctx=i==0?0:i<=length/8?1:i<=length/4?2:3;level=std::min(mag,3);
                emit(BaseEob,level-1,ctx,i,pos,mag);
            }else{
                int m=neighbor(row,col,0,1,3)+neighbor(row,col,1,0,3)+neighbor(row,col,1,1,3)+neighbor(row,col,0,2,3)+neighbor(row,col,2,0,3);
                int ctx=pos==0?0:std::min((m+1)>>1,4)+offset[std::min(row,4)][std::min(col,4)];
                level=std::min(mag,3);emit(Base,level,ctx,i,pos,mag);
            }
            if(level>2){
                int m=neighbor(row,col,0,1,15)+neighbor(row,col,1,0,15)+neighbor(row,col,1,1,15);
                int ctx=std::min((m+1)>>1,6)+(pos==0?0:row<2&&col<2?7:14);
                for(int j=0;j<4;j++){int b=std::min(std::max(mag-level,0),3);emit(Br,b,ctx,i,pos,level);level+=b;if(b<3)break;}
            }
            quant[pos]=level;
        }
        for(int i=0;i<eob;i++){
            int pos=scan[i],level=quant[pos],sign=q[pos]<0;if(!level)continue;
            emit(i==0?DcSign:Sign,sign,i==0?signctx:0,i,pos,level);
            if(level>14){
                int v=std::abs(q[pos])-14,bits=0;for(int x=v;x;x>>=1)++bits;
                for(int j=1;j<bits;j++)emit(GolombLength,0,0,i,pos,level);
                emit(GolombLength,1,0,i,pos,level);
                for(int j=bits-2;j>=0;j--)emit(GolombData,(v>>j)&1,0,i,pos,level);
                level=v+14;
            }
            cul+=level;if(pos==0)dc=sign?1:2;
        }
    }
    PyObject* list=PyList_New(rows.size());if(!list)return nullptr;
    for(size_t i=0;i<rows.size();i++){
        const auto& r=rows[i];PyObject* x=Py_BuildValue("(iiiiii)",r.field,r.symbol,r.context,r.ordinal,r.position,r.level);
        if(!x){Py_DECREF(list);return nullptr;}PyList_SET_ITEM(list,i,x);
    }
    return Py_BuildValue("(Nii)",list,std::min(cul,63),dc);
}
PyMethodDef methods[]={{"plan",plan,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
PyModuleDef module={PyModuleDef_HEAD_INIT,"_coeff_plan",nullptr,-1,methods};
}
PyMODINIT_FUNC PyInit__coeff_plan(){return PyModule_Create(&module);}
