# Windows portable paketo atkūrimas

Galutiniam naudotojui skirtas `BackUp_Studio_Windows_x64.zip`: išskleisti ir
paleisti `BackUpStudio.exe`. Šios kūrimo priemonės reikalingos tik kūrėjui.

## Pakavimas Linux aplinkoje

Reikia Python 3.10+, `gcc-mingw-w64-x86-64-posix` ir `msitools`.
`app.ico`, paleidiklio C kodas, manifestas ir resursai yra šiame aplanke.

```sh
python3 packaging/build_portable.py --cache ../packaging-cache --output ../dist
```

Jei Debian / Ubuntu kūrimo paketai išskleisti lokaliai, nurodykite jų šaknį:

```sh
python3 packaging/build_portable.py --tools-root ../packaging-tools --cache ../packaging-cache --output ../dist
```

Kūrimo skriptas atsisiunčia du konkrečius oficialius Python.org failus,
patikrina įtvirtintas SHA-256 sumas, išskleidžia reikalingus komponentus ir
sukompiliuoja Windows PE32+ GUI paleidiklį. MSI tik išskleidžiamas; niekas
neįdiegiama galutinio naudotojo kompiuteryje. Tcl/Tk scenarijai iš oficialių
ZIP išskleidžiami ir pasirenkami absoliučiais keliais.

Rezultatas: `dist/BackUp_Studio_Windows_x64.zip` ir `dist/BackUpStudio`.
Pakartotiniam kūrimui pasirinkite naują išvesties aplanką arba pirmiau
perkelkite seną `dist/BackUpStudio`.

## Moduliai

Į paketą kopijuojami tik `packaging/versioning.py` sąraše `APP_MODULES` nurodyti
programos moduliai. Pridėję naują `*.py` failą šaltinio šaknyje, įrašykite jį ten;
`tests/test_packaging.py` patikrina, kad sąrašas sutampa su failais.

## Versijos

Vienintelis versijos šaltinis – `APP_VERSION` faile `config.py`. Iš jo
`packaging/versioning.py` užpildo `launcher.rc` ir `launcher.manifest` šablonus,
`Komponentai.json` bei EXE „Properties → Details“ laukus. Paketo leidimo numeris
(`PACKAGE_REVISION`) yra `versioning.py` faile; didinkite jį kiekvienam ZIP.

Atnaujinant tik programos kodą su `update_portable.py --reuse-launcher`, EXE
mašininis kodas nekeičiamas. Windows aplinkoje skriptas automatiškai perrašo jo
versijos ir manifesto resursus (`stamp_version.py`). Linux aplinkoje išvedamas
įspėjimas; tada prieš platinant paleiskite Windows sistemoje:

```bat
python packaging\stamp_version.py dist\BackUpStudio\BackUpStudio.exe
```

Resursus keiskite prieš pasirašymą: bet koks EXE pakeitimas parašą panaikina.

## Paleidimo struktūra

- `BackUpStudio.exe` įkelia tik gretimą `_internal/python314.dll` ir kviečia
  viešą `Py_Main` API. Atskiro terminalo ar Python proceso neatidaro.
- `python314._pth` ir `-I` izoliuoja importus nuo sistemos Python, registro,
  vartotojo paketų bei `PYTHONPATH`. `-B` neleidžia rašyti bytecode į paketą.
- Python kodas yra `_internal/app`; Tcl/Tk DLL – `_internal/DLLs`.
- `portable_bootstrap.py` nustato Tcl/Tk vietas, lango identitetą ir žurnalą.
- Manifestas prašo įprastų vartotojo teisių (`asInvoker`).
- Pakete paliktos originalios bibliotekų licencijos ir failų SHA-256 sąrašas.

## Patikros ribos

Statinė PE/importų patikra neįrodo veikimo konkrečiame Windows kompiuteryje.
Prieš platinant kaip patikrintą Windows leidimą, švarioje Windows 10/11 x64
aplinkoje be įdiegto Python paleiskite EXE, demonstraciją ir `--self-test`.
Patikrinkite kelią su tarpais bei lietuviškomis raidėmis, įprastą vartotoją,
kopijavimą ir atkūrimą su laikinais failais. Naudotojo duomenų tam nereikia.

EXE nėra pasirašytas sertifikatu. Komponentų parašai iš originalių binarinių
failų nešalinami; paleidiklio leidėjo pasirašymas yra atskiras platinimo žingsnis.

## Naujos versijos leidimas (Windows)

1. `config.py` padidinkite `APP_VERSION`, o `packaging/versioning.py` –
   `PACKAGE_REVISION`. Atnaujinkite `README.md`, `README_EN.md`,
   `packaging/SKAITYTI.txt` ir `packaging/VALIDATION.md`.
2. Paleiskite testus šaltinyje:

   ```bat
   py -3 -m unittest discover -s tests
   ```

3. Sukurkite paketą iš ankstesnio patikrinto paketo (EXE resursai perrašomi
   automatiškai; išvesties aplankas turi būti naujas):

   ```bat
   py -3 packaging\update_portable.py --previous ..\dist\BackUpStudio --output ..\dist-new --reuse-launcher
   ```

4. Patikrinkite paketą: `..\dist-new\BackUpStudio\BackUpStudio.exe --self-test`
   (rezultatas `%LOCALAPPDATA%\BackUpStudio\startup.log`).
5. Įrašykite pakeitimus, sukurkite žymą ir išsiųskite:

   ```bat
   git commit -am "BackUp Studio X.Y.Z"
   git tag -a vX.Y.Z -m "BackUp Studio X.Y.Z"
   git push origin main vX.Y.Z
   ```

6. GitHub → Releases → „Draft a new release“, pasirinkite žymą `vX.Y.Z` ir
   pridėkite `BackUp_Studio_Windows_x64.zip`. README nuoroda
   `releases/latest` visada rodo naujausią leidimą.
7. Naują `..\dist-new\BackUpStudio` naudokite kaip `--previous` kitam leidimui.
