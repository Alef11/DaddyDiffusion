use std::path::Path;

fn main() {
    println!("cargo:rerun-if-changed=payload/payload.zip");
    println!("cargo:rerun-if-changed=payload/payload.id");
    println!("cargo:rerun-if-changed=assets/icon.ico");

    if !Path::new("payload/payload.zip").exists() || !Path::new("payload/payload.id").exists() {
        panic!("payload/payload.zip is missing - build with scripts/build.ps1, which creates it first");
    }

    #[cfg(windows)]
    {
        let mut res = winresource::WindowsResource::new();
        if Path::new("assets/icon.ico").exists() {
            res.set_icon("assets/icon.ico");
        }
        res.set("ProductName", "DaddyDiffusion");
        res.set("FileDescription", "DaddyDiffusion - local AI image studio");
        res.set("CompanyName", "DaddyDiffusion");
        if let Err(e) = res.compile() {
            // A missing resource compiler only costs us the icon; don't fail the build.
            println!("cargo:warning=could not embed icon/version info: {e}");
        }
    }
}
