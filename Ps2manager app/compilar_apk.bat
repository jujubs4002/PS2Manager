@echo off
setlocal
set "JAVA_HOME=C:\Users\67TUFF\AppData\Local\Android\jdk-17"
set "ANDROID_HOME=C:\Users\67TUFF\AppData\Local\Android\Sdk"
set "GRADLE_BIN=C:\Users\67TUFF\AppData\Local\Android\gradle-8.10.2\bin\gradle.bat"

cd /d "%~dp0app_source"
echo Compilando PS2Manager v0.3 Beta APK...
call "%GRADLE_BIN%" assembleRelease --no-daemon
if exist "app\build\outputs\apk\release\app-release.apk" (
    copy /Y "app\build\outputs\apk\release\app-release.apk" "%~dp0PS2Manager_v0.3_Beta_Android.apk" >nul
    echo.
    echo [SUCESSO] APK gerado em: "%~dp0PS2Manager_v0.3_Beta_Android.apk"
) else (
    echo.
    echo [ERRO] Falha ao compilar o APK.
)
pause
