Name:           maps-notion-backup
Version:        %{?app_version}%{!?app_version:1.0.0}
Release:        1%{?dist}
Summary:        Back up Google Maps saved lists into a Notion database
# The app itself has no license file yet; the bundled Material Icons font is Apache-2.0.
License:        LicenseRef-Unspecified AND Apache-2.0
URL:            https://github.com/FarPrince/maps-list-to-notion
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3
BuildRequires:  desktop-file-utils
Requires:       python3
Requires:       python3-pyside6
Requires:       qt6-qtdeclarative
Requires:       libsecret
Recommends:     libnotify
Recommends:     systemd

%description
A Qt Quick (Material 3 Expressive) app that mirrors Google Maps saved lists into a Notion database you
choose: one row per place with its note, Google's description and category, address, link and the lists
it's in. It can sync automatically through a systemd user timer.

%prep
%autosetup

%build

%install
dest=%{buildroot}%{_datadir}/%{name}
mkdir -p $dest/icons
cp -a *.py qml fonts $dest/
cp -a icons/*.png $dest/icons/
%{python3} -m compileall -q -d %{_datadir}/%{name} $dest

mkdir -p %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/%{name} <<'SH'
#!/bin/sh
exec /usr/bin/python3 %{_datadir}/%{name}/app.py "$@"
SH
chmod 755 %{buildroot}%{_bindir}/%{name}

for n in 16 22 24 32 48 64 128 256 512; do
    install -Dm644 icons/$n.png %{buildroot}%{_datadir}/icons/hicolor/${n}x${n}/apps/io.github.farprince.MapsNotionBackup.png
done

mkdir -p %{buildroot}%{_datadir}/applications
cat > %{buildroot}%{_datadir}/applications/io.github.farprince.MapsNotionBackup.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Maps to Notion
Comment=Back up Google Maps lists to a Notion database
Exec=maps-notion-backup
Icon=io.github.farprince.MapsNotionBackup
Terminal=false
Categories=Utility;
StartupWMClass=io.github.farprince.MapsNotionBackup
DESKTOP
desktop-file-validate %{buildroot}%{_datadir}/applications/io.github.farprince.MapsNotionBackup.desktop

%check
%{python3} -m unittest discover -s tests

%files
%doc README.md
%license fonts/LICENSE-material-icons.txt
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/io.github.farprince.MapsNotionBackup.desktop
%{_datadir}/icons/hicolor/*/apps/io.github.farprince.MapsNotionBackup.png

%changelog
* Mon Nov 23 2026 FarPrince - 1.0.0-1
- First packaged release
