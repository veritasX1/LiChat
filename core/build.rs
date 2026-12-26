//! ggwave (C++, ggwave/) for „Koppeln per Ton“ – only for the two apps, not for the plain crate.
fn main() {
    println!("cargo:rerun-if-changed=ggwave");
    println!("cargo:rerun-if-changed=src/ton.cpp");
    if std::env::var_os("CARGO_FEATURE_TON").is_none() {
        return;
    }
    let mut build = cc::Build::new();
    build.cpp(true).std("c++11").file("src/ton.cpp").include("ggwave/include").include("ggwave/src").warnings(false).define("NDEBUG", None);
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        build.cpp_link_stdlib("c++_static"); // no second library in the APK
        println!("cargo:rustc-link-lib=c++abi");
    }
    build.compile("ggwave");
}
