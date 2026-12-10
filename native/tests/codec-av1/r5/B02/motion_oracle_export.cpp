// CPU same-policy diagnostic export. Reuse the existing independent oracle;
// do not call a GPU provider or label output as physical GPU evidence.
#define main prior_motion_fixture_main
#include "integer_motion_real.cpp"
#undef main
int main(int argc,char** argv){try{
    need(argc==3,"luma pair, output");
    std::vector<uint8_t> a(W*H),b(W*H);std::ifstream f(argv[1],std::ios::binary);
    f.read(reinterpret_cast<char*>(b.data()),b.size());f.read(reinterpret_cast<char*>(a.data()),a.size());
    need(bool(f)&&f.peek()==EOF,"exact luma pair");auto out=oracle(a,b);auto half=half_oracle(a,b,out);
    std::ofstream o(argv[2],std::ios::binary);o.write(reinterpret_cast<const char*>(out.data()),N*sizeof(Top));o.write(reinterpret_cast<const char*>(half.data()),N*sizeof(HalfTop));need(bool(o),"write");
    std::cout<<"B02_CPU_ORACLE_EXPORT blocks="<<N<<" PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}return 0;}
