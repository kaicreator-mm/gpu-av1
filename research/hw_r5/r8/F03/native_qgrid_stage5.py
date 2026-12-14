"""Bounded low-Q RD pressure using committed superblock rate estimates.
Q remains unchanged; final actual packet and compression guards remain unchanged.
Candidate only, no formal authority or production merge.
"""
import pathlib,hashlib,sys,shutil
src,dst=map(pathlib.Path,sys.argv[1:]);assert not dst.exists();shutil.copytree(src,dst,symlinks=True)
def one(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b,1)
def edit(path,pin,fn):
 p=dst/path;assert hashlib.sha256(p.read_bytes()).hexdigest()==pin,path;p.write_text(fn(p.read_text()))
def key(s):
 s=s.replace("selected_lambda(native_qindex())","active_lambda()")
 s=one(s,"static double selected_lambda(int q);",'''static double selected_lambda(int q);
thread_local double local_rd_lambda=0;
double active_lambda(){return local_rd_lambda>0?local_rd_lambda:selected_lambda(native_qindex());}
struct RdScope {
 double prior;
 explicit RdScope(double value):prior(local_rd_lambda){local_rd_lambda=value;}
 ~RdScope(){local_rd_lambda=prior;}
 RdScope(const RdScope&)=delete;
};''')
 s=one(s,"    bool intra_gpu{};const IntraSparseExecutor* sparse{};",'''    double committed_rate_bits{};
    bool budgeted()const{return native_qindex()==8||native_qindex()==32;}
    double sb_lambda()const{
        if(!budgeted())return 0;
        const double target=0.9*8*((w==640?12500:50000)-512);
        const double count=(w/64)*(h/64);
        const double pressure=result.sb?committed_rate_bits*count/(target*result.sb):1;
        return std::max(selected_lambda(native_qindex()),selected_lambda(128)*std::exp2(std::clamp(4*(pressure-1),0.0,6.0)));
    }
    void charge(const Rows& selected){if(budgeted())committed_rate_bits+=rate(selected);}
    bool intra_gpu{};const IntraSparseExecutor* sparse{};''')
 s=one(s,"        append(f.rows,rows);","        f.charge(rows);append(f.rows,rows);")
 s=one(s,"    auto intra=[&](int bx,int by){","    auto intra=[&](int bx,int by){\n        RdScope rd(f.sb_lambda());")
 return s
edit("native/src/key_encoder.cpp","e31a083d834f685bd66c24fcd57c092f723341ea0a41d90db40e832747b871ab",key)
def inter(s):
 s=s.replace("selected_lambda(native_qindex())","active_lambda()")
 return one(s,"std::unique_ptr<SelectedInter> select_sb(Frame& f,const gav1_frame_view& ref,PreparedSB& data,int bx,int by){","std::unique_ptr<SelectedInter> select_sb(Frame& f,const gav1_frame_view& ref,PreparedSB& data,int bx,int by){\n    RdScope rd(f.sb_lambda());")
edit("native/src/inter_controller.inc","c2edce4fcd50d315f55994ade621497e988b0b0bba941916b7dd37ab252ec083",inter)
print("LOW_Q_BOUNDED_RD_SOURCE_READY")
