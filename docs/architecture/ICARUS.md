# Optional Icarus runtime in Windows builds

CircuitBench calls the Icarus compiler and runtime through its Python HDL API. The local Windows build can carry the native executables and their companion DLLs in the PyInstaller payload. A Python parser alone cannot execute the supported Verilog and SystemVerilog timing semantics.

Prepare the runtime from MSYS2 UCRT64 using the [Icarus package and source links](https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-iverilog). Install the package with its dependencies, then run pack-icarus.ps1 with the UCRT64 prefix and build-windows.ps1. The build script also accepts an explicit IcarusRoot staging folder. The attached compiler distribution is tested locally and is separate from the project's source tree.

The verification build uses Icarus 13.0 from the MSYS2 UCRT64 package 1~13.0-2. The MSYS2 package page links the corresponding source archive, package recipe and upstream repository. The runtime payload includes the package license files under runtime/iverilog/share/licenses for Icarus and the native dependencies. Consult the [MSYS2 UCRT64 package index](https://packages.msys2.org/package/) for the dependency source packages. Preserve the package versions, license files, and corresponding source information when preparing a public distribution.

CircuitBench resolves explicit IVERILOG and VVP settings first, then the bundled runtime and PATH. CB_ICARUS_ROOT can point Python or a development checkout at a staged tree. The staged runtime does not change PATH system-wide.
