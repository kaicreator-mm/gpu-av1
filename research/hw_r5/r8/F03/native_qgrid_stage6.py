"""F03 stage6 targeted SD budget startup calibration.
No Q/header/coefficients, HD policy, packet or formal threshold changes.
"""
import hashlib,pathlib,shutil,sys
src,dst=map(pathlib.Path,sys.argv[1:])
assert not dst.exists()
shutil.copytree(src,dst,symlinks=True)
p=dst/"native/src/key_encoder.cpp"
assert hashlib.sha256(p.read_bytes()).hexdigest()=="e5a910cca94663a8aa89b2a80ed310e4f0242d8244d790cb2bc8f9696bc3596b"
s=p.read_text()
a="return std::max(selected_lambda(native_qindex()),selected_lambda(128)*std::exp2(std::clamp(4*(pressure-1),0.0,6.0)));"
assert s.count(a)==1
s=s.replace(a,"// Short SD rasters have fewer feedback opportunities; start with a\n        // stronger existing RD weight, still using the requested Q tables.\n        const double floor=selected_lambda(w==640?192:128);\n        return std::max(selected_lambda(native_qindex()),floor*std::exp2(std::clamp(4*(pressure-1),0.0,6.0)));")
p.write_text(s)
print("SD_LOW_Q_BOUNDED_STARTUP_READY")
