# Third-party notices

## Bundled software

[pyodbc 5.5.0](https://pypi.org/project/pyodbc/5.5.0/) by Michael Kleehammer and contributors is distributed under [MIT-0](package/vendor/LICENSE.txt). The Windows x64 CPython 3.14 extension in this package has been modified to import the standard `msvcp140.dll` instead of the wheel’s private copy. The source checkout includes the reproducible conversion in `docs/prepare_pyodbc.py`.

## External dependencies

Users install Sublime Text, Microsoft Visual C++ Redistributable (x64) and Microsoft ODBC Driver for SQL Server separately. Each remains subject to its publisher’s license. This package distributes no Microsoft runtime or ODBC driver DLLs.

The [project MIT license](LICENSE) covers the original SQL Server Explorer code and documentation.
