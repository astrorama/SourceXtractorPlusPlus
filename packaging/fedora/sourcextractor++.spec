%global appdir %{_libexecdir}/sourcextractor++
%global __provides_exclude_from ^%{_libexecdir}/sourcextractor[+][+]/.*$
# These SONAMEs belong to private libraries shipped in this same package.
%global alexandria_libs AlexandriaKernel|Configuration|FilePool|MathUtils|Pyston|SourceCatalog|Table|XYDataset
%global sourcextractor_libs ModelFitting|SEFramework|SEImplementation|SEMain|SEUtils
%global __requires_exclude ^lib(%{alexandria_libs}|%{sourcextractor_libs}|ElementsKernel)[.]so([(]|$)
%global source_base https://github.com/astrorama

Name:           sourcextractor++
Version:        %{sourcextractor_version}
Release:        %{sourcextractor_rpm_release}%{?dist}
Summary:        Extract catalogs of sources from astronomical images
License:        LGPL-3.0-or-later
URL:            %{source_base}/SourceXtractorPlusPlus
Source0:        %{url}/archive/%{sourcextractor_revision}.tar.gz#/SourceXtractorPlusPlus.tar.gz
Source1:        %{source_base}/Elements/archive/refs/tags/%{elements_version}.tar.gz#/Elements.tar.gz
Source2:        %{source_base}/Alexandria/archive/refs/tags/%{alexandria_version}.tar.gz#/Alexandria.tar.gz
Patch0:         boost-compat.patch

BuildRequires:  blas-devel
BuildRequires:  boost-devel
BuildRequires:  boost-python3-devel
BuildRequires:  CCfits-devel
BuildRequires:  cfitsio-devel
BuildRequires:  cmake
BuildRequires:  fftw-devel
BuildRequires:  gcc-c++
BuildRequires:  gmock-devel
BuildRequires:  gsl-devel
BuildRequires:  lapack-devel
BuildRequires:  levmar-devel
BuildRequires:  log4cpp-devel
BuildRequires:  make
BuildRequires:  ncurses-devel
BuildRequires:  onnxruntime-devel
BuildRequires:  python3-astropy
BuildRequires:  python3-devel
BuildRequires:  python3-numpy
BuildRequires:  python3-pytest
BuildRequires:  python3-setuptools
BuildRequires:  readline-devel
BuildRequires:  wcslib-devel
BuildRequires:  which
Requires:       python3-astropy
Requires:       python3-numpy
Provides:       bundled(elements) = %{elements_version}
Provides:       bundled(alexandria) = %{alexandria_version}

%description
SourceXtractor++ detects and measures sources in astronomical images and writes
their properties to a catalog.

%prep
%setup -q -c -a 1 -a 2
%patch -P 0 -p1

%build
%set_build_flags
export CMAKE_PROJECT_PATH="$PWD"
export CMAKEFLAGS="-DPYTHON_EXPLICIT_VERSION=3 -DUSE_SPHINX=OFF -DSQUEEZED_INSTALL=OFF \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_POLICY_DEFAULT_CMP0148=OLD -DCMAKE_POLICY_DEFAULT_CMP0167=OLD \
  -DELEMENTS_USE_RPATH=OFF -DELEMENTS_DETACHED_DEBINFO=OFF \
  -DCMAKE_INSTALL_RPATH=%{appdir}/lib -DTEST_JUNIT_REPORT=OFF"
make -C Elements %{?_smp_mflags} VERBOSE=1 install CMAKEFLAGS="$CMAKEFLAGS -DELEMENTS_BUILD_TESTS=OFF"
export CMAKE_PREFIX_PATH=$(realpath Elements/InstallArea/*/cmake)
make -C Alexandria %{?_smp_mflags} VERBOSE=1 install CMAKEFLAGS="$CMAKEFLAGS -DELEMENTS_BUILD_TESTS=OFF"
make -C SourceXtractorPlusPlus %{?_smp_mflags} VERBOSE=1 install \
  CMAKEFLAGS="$CMAKEFLAGS -DCMAKE_REQUIRE_FIND_PACKAGE_Levmar=ON -DCMAKE_REQUIRE_FIND_PACKAGE_GSL=ON \
  -DCMAKE_REQUIRE_FIND_PACKAGE_OnnxRuntime=ON -DCMAKE_REQUIRE_FIND_PACKAGE_GMock=ON"

%install
app="%{buildroot}%{appdir}"
sourcextractor_install=$(realpath SourceXtractorPlusPlus/InstallArea/*)
alexandria_install=$(realpath Alexandria/InstallArea/*)
elements_install=$(realpath Elements/InstallArea/*)
install -d "$app"/{bin,conf,lib,python} "%{buildroot}%{_bindir}"
install -m 755 "$sourcextractor_install/bin/sourcextractor++" "$app/bin/"
install -m 755 "$sourcextractor_install"/lib/lib{ModelFitting,SEFramework,SEImplementation,SEMain,SEUtils}.so \
  "$app/lib/"
install -m 755 "$alexandria_install"/lib/lib{AlexandriaKernel,Configuration,FilePool,MathUtils,Pyston}.so \
  "$alexandria_install"/lib/lib{SourceCatalog,Table,XYDataset}.so "$app/lib/"
install -m 755 "$elements_install/lib/libElementsKernel.so" "$app/lib/"
install -m 755 "$sourcextractor_install/python/_SourceXtractorPy.so" "$app/python/"
cp -r "$sourcextractor_install/python/sourcextractor" "$app/python/"
install -m 644 "$sourcextractor_install/conf/sourcextractor++.conf" "$app/conf/"

cat > "%{buildroot}%{_bindir}/sourcextractor++" <<'EOF'
#!/bin/sh
export ELEMENTS_CONF_PATH="%{appdir}/conf${ELEMENTS_CONF_PATH:+:$ELEMENTS_CONF_PATH}"
export PYTHONPATH="%{appdir}/python${PYTHONPATH:+:$PYTHONPATH}"
exec "%{appdir}/bin/sourcextractor++" "$@"
EOF
chmod 755 "%{buildroot}%{_bindir}/sourcextractor++"

cp Elements/LICENSE.md LICENSE.Elements
cp Alexandria/LICENSE LICENSE.Alexandria

%check
export CMAKE_PROJECT_PATH="$PWD"
export CMAKE_PREFIX_PATH=$(realpath Elements/InstallArea/*/cmake)
make -C SourceXtractorPlusPlus %{?_smp_mflags} tests ARGS=--output-on-failure
python3 SourceXtractorPlusPlus/.github/scripts/check_ctest_report.py \
  SourceXtractorPlusPlus/build/Testing/JUnitTestReport.xml

%files
%license SourceXtractorPlusPlus/LICENSE LICENSE.Elements LICENSE.Alexandria
%{_bindir}/sourcextractor++
%{appdir}/

%changelog
* Thu Dec 03 2026 SourceXtractor++ maintainers
- Build the upstream Fedora release package.
