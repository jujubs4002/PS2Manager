package com.ps2manager.app.core

import android.app.ActivityManager
import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Color
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.SoundPool
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.PrintWriter
import java.io.RandomAccessFile
import java.io.StringWriter
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

const val APP_NAME = "PS2 MANAGER"
const val APP_VERSION = "0.3 Beta"
const val APP_BUILTIN_PATCH_LEVEL = 1

val THEMES: Map<String, Map<String, String>> = linkedMapOf(
    "Midnight Neon" to mapOf(
        "bg_main" to "#121417", "bg_sidebar" to "#0D0F12", "card_base" to "#181B20",
        "card_hover" to "#21262E", "accent" to "#1E64D8", "accent_hover" to "#1854B8",
        "text_main" to "#ECEFF4", "text_muted" to "#8B93A1", "success" to "#1E9E55",
        "warning" to "#D48817", "danger" to "#D13B3B", "border" to "#262B34",
        "chip_bg" to "#1F242C", "highlight" to "#5294F5"
    ),
    "PS2 Classic" to mapOf(
        "bg_main" to "#0E1116", "bg_sidebar" to "#090B0F", "card_base" to "#151921",
        "card_hover" to "#1D232E", "accent" to "#2171E5", "accent_hover" to "#1A5DC2",
        "text_main" to "#EEF2F7", "text_muted" to "#8A95A8", "success" to "#1E9E55",
        "warning" to "#D48817", "danger" to "#D13B3B", "border" to "#232A38",
        "chip_bg" to "#1B212C", "highlight" to "#66A3FF"
    ),
    "Dark" to mapOf(
        "bg_main" to "#141416", "bg_sidebar" to "#0E0E10", "card_base" to "#1B1B1F",
        "card_hover" to "#24242A", "accent" to "#2B72D6", "accent_hover" to "#215DB3",
        "text_main" to "#E8E9EC", "text_muted" to "#90939C", "success" to "#1E9E55",
        "warning" to "#D48817", "danger" to "#D13B3B", "border" to "#2A2A31",
        "chip_bg" to "#222228", "highlight" to "#6EA8F8"
    ),
    "Ocean" to mapOf(
        "bg_main" to "#10171F", "bg_sidebar" to "#0B1016", "card_base" to "#16202B",
        "card_hover" to "#1E2B39", "accent" to "#0E86B8", "accent_hover" to "#0B6E99",
        "text_main" to "#EDF3F8", "text_muted" to "#8597AA", "success" to "#189989",
        "warning" to "#D48817", "danger" to "#D13B4F", "border" to "#233242",
        "chip_bg" to "#1C2836", "highlight" to "#4CB7E6"
    ),
    "Obsidian" to mapOf(
        "bg_main" to "#0D0D0F", "bg_sidebar" to "#08080A", "card_base" to "#151518",
        "card_hover" to "#1E1E23", "accent" to "#C92A3E", "accent_hover" to "#A82132",
        "text_main" to "#F0F0F2", "text_muted" to "#9696A0", "success" to "#1E9E55",
        "warning" to "#C78A18", "danger" to "#D13B3B", "border" to "#26262D",
        "chip_bg" to "#1D1D22", "highlight" to "#E85C6E"
    ),
    "Light" to mapOf(
        "bg_main" to "#F4F5F7", "bg_sidebar" to "#EAECEF", "card_base" to "#FFFFFF",
        "card_hover" to "#F1F3F6", "accent" to "#1B5FD1", "accent_hover" to "#154EB0",
        "text_main" to "#171A20", "text_muted" to "#5C6472", "success" to "#168043",
        "warning" to "#B4690E", "danger" to "#C02D2D", "border" to "#D4D8DF",
        "chip_bg" to "#E7EBF1", "highlight" to "#1B5FD1"
    ),
    "Natal" to mapOf(
        "bg_main" to "#0B1512", "bg_sidebar" to "#07100D", "card_base" to "#11221C",
        "card_hover" to "#183028", "accent" to "#C92A3E", "accent_hover" to "#A71F31",
        "text_main" to "#F4F7F5", "text_muted" to "#9BB2A7", "success" to "#22A960",
        "warning" to "#E3A82B", "danger" to "#D93B48", "border" to "#1F3B31",
        "chip_bg" to "#162C24", "highlight" to "#F5C451"
    )
)

val ANIM_STYLES = listOf("Slide", "Rise", "Zoom", "Step")
val LANGS = mapOf("EN" to 0, "PT_BR" to 1, "PT" to 2, "ES" to 3, "RU" to 4, "JA" to 5)

val TRANSLATIONS: Map<String, List<String>> = mapOf(
    "nav_sec_main" to listOf("GENERAL", "INÍCIO", "INÍCIO", "INICIO", "ГЛАВНАЯ", "ホーム"),
    "nav_sec_install" to listOf("INSTALLATION", "INSTALAÇÃO", "INSTALAÇÃO", "INSTALACIÓN", "УСТАНОВКА", "インストール"),
    "nav_sec_media" to listOf("OPL & MEDIA", "OPL & MÍDIA", "OPL & MÉDIA", "OPL Y MEDIOS", "OPL И МЕДИА", "OPL・メディア"),
    "nav_sec_disk" to listOf("DISC & TOOLS", "DISCO & FERRAMENTAS", "DISCO & FERRAMENTAS", "DISCO Y HERRAMIENTAS", "ДИСК И УТИЛИТЫ", "ディスク・ツール"),
    "nav_sec_tools" to listOf("TOOLS", "FERRAMENTAS", "FERRAMENTAS", "HERRAMIENTAS", "ИНСТРУМЕНТЫ", "ツール"),
    "tab_dash" to listOf("Overview", "Painel Geral", "Painel Geral", "Panel General", "Обзор", "概要"),
    "tab_lib" to listOf("Game Library", "Biblioteca", "Biblioteca", "Biblioteca", "Библиотека", "ライブラリ"),
    "tab_iso_dl" to listOf("Download ISOs", "Baixar ISOs", "Descarregar ISOs", "Descargar ISOs", "Скачать ISO", "ISOダウンロード"),
    "tab_install" to listOf("Install ISO", "Instalar ISO", "Instalar ISO", "Instalar ISO", "Установить ISO", "ISO転送"),
    "tab_archive_inst" to listOf("Install Archive", "Extrair e Instalar", "Extrair e Instalar", "Extraer e Instalar", "Из архива на USB", "圧縮ファイル転送"),
    "tab_batch" to listOf("Batch Queue", "Fila em Lote", "Fila por Lotes", "Cola por Lotes", "Пакетная очередь", "一括キュー"),
    "tab_usb" to listOf("USB & Defrag", "Otimizador USB", "Otimizador USB", "Optimizador USB", "USB и Дефраг", "USB管理・最適化"),
    "tab_opl_cfg" to listOf("OPL Modes & GSM", "Configurações OPL", "Configurações OPL", "Ajustes OPL y GSM", "Режимы OPL и GSM", "OPL互換・GSM設定"),
    "tab_art" to listOf("OPL Artwork", "Capas & Artes OPL", "Capas & Artes OPL", "Carátulas OPL", "Обложки OPL", "OPLアート取得"),
    "tab_mc" to listOf("Memory Card", "Memory Card", "Cartão de Memória", "Memory Card", "Карта памяти", "メモリーカード"),
    "tab_emu" to listOf("PCSX2 Runner", "Emulador PCSX2", "Emulador PCSX2", "Emulador PCSX2", "Эмулятор PCSX2", "PCSX2テスト"),
    "tab_burn" to listOf("DVD Burner", "Gravador de DVD", "Gravador de DVD", "Grabar DVD", "Запись DVD", "DVD書き込み"),
    "sub_clone" to listOf("  Clone Drive", "  Clonar Pendrive", "  Clonar Unidade", "  Clonar Unidad", "  Клонировать диск", "  ドライブ複製"),
    "tab_mig" to listOf("Clone & Format", "Clonar & Formatar", "Clonar & Formatar", "Clonar y Formatear", "Клон и Формат", "複製・フォーマット"),
    "tab_apps" to listOf("OPL Apps (.ELF)", "Aplicativos ELF", "Aplicações ELF", "Aplicaciones ELF", "OPL Приложения", "OPLアプリ (.ELF)"),
    "tab_iso" to listOf("ISO / ZSO Studio", "Estúdio ISO / ZSO", "Estúdio ISO / ZSO", "Estudio ISO / ZSO", "Студия ISO / ZSO", "ISO / ZSOツール"),
    "tab_pops" to listOf("PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)", "PS1 POPStarter (.VCD)"),
    "tab_rip" to listOf("Optical Disc Rip", "Leitor de Disco (RIP)", "Leitor de Disco (RIP)", "Lector de Disco (RIP)", "Привод DVD/CD", "光学ディスク抽出"),
    "tab_util" to listOf("USBUtil Split", "USBUtil (Dividir)", "USBUtil (Dividir)", "USBUtil (Dividir)", "USBUtil (Разделение)", "USBUtil分割"),
    "tab_disc" to listOf("Disc Inspector", "Analisador de Disco", "Analisador de Disco", "Analizador de Disco", "Анализатор диска", "ディスク検査"),
    "tab_set" to listOf("Preferences", "Configurações", "Definições", "Ajustes", "Настройки", "環境設定"),
    "tab_more" to listOf("Advanced Tools  ›", "Mais Ferramentas  ›", "Mais Ferramentas  ›", "Más Herramientas  ›", "Инструменты  ›", "高度なツール  ›"),
    "tab_patcher" to listOf("16:9 & NTSC Patcher", "Patcher 16:9 & NTSC", "Patcher 16:9 & NTSC", "Parche 16:9 y NTSC", "Патчер 16:9 и NTSC", "16:9・NTSCパッチ"),
    "tab_cht" to listOf("Cheats (.CHT)", "Cheats (.CHT)", "Cheats (.CHT)", "Cheats (.CHT)", "Читы (.CHT)", "チート管理 (.CHT)"),
    "tab_apa" to listOf("APA HDD Explorer", "Explorador HDD APA", "Explorador HDD APA", "Explorador HDD APA", "Проводник APA HDD", "APA HDD管理"),

    "btn_back" to listOf("‹  Main Menu", "‹  Menu Principal", "‹  Menu Principal", "‹  Menú Principal", "‹  Главное меню", "‹  メインメニュー"),
    "btn_select" to listOf("Select...", "Selecionar...", "Selecionar...", "Seleccionar...", "Выбрать...", "選択..."),
    "btn_browse" to listOf("Browse...", "Procurar...", "Procurar...", "Examinar...", "Обзор...", "参照..."),
    "btn_cancel" to listOf("Cancel", "Cancelar", "Cancelar", "Cancelar", "Отмена", "キャンセル"),
    "btn_close" to listOf("Close", "Fechar", "Fechar", "Cerrar", "Закрыть", "閉じる"),
    "btn_refresh" to listOf("Refresh", "Atualizar", "Atualizar", "Actualizar", "Обновить", "更新"),
    "btn_save" to listOf("Save", "Salvar", "Guardar", "Guardar", "Сохранить", "保存"),
    "btn_open_folder" to listOf("Open Folder", "Abrir Pasta", "Abrir Pasta", "Abrir Carpeta", "Открыть папку", "フォルダを開く"),
    "confirm" to listOf("Confirm", "Confirmar", "Confirmar", "Confirmar", "Подтверждение", "確認"),
    "success" to listOf("Success", "Sucesso", "Sucesso", "Éxito", "Успешно", "成功"),
    "error" to listOf("Error", "Erro", "Erro", "Error", "Ошибка", "エラー"),
    "warning" to listOf("Warning", "Aviso", "Aviso", "Aviso", "Предупреждение", "警告"),
    "warn_title" to listOf("Important Warning", "Aviso Importante", "Aviso Importante", "Aviso Importante", "Важное предупреждение", "重要なお知らせ"),

    "dash_sub" to listOf("Overview of your PlayStation 2 library, connected OPL drives, and quick actions.", "Visão geral da sua biblioteca de PS2, pendrives OPL conectados e atalhos rápidos.", "Visão geral da sua biblioteca PS2, unidades OPL ligadas e atalhos rápidos.", "Resumen de tu biblioteca de PS2, unidades OPL conectadas y accesos rápidos.", "Обзор вашей библиотеки PS2, подключенных накопителей OPL и быстрых действий.", "PS2ライブラリ、接続中のOPLドライブ、クイックアクションの概要。"),
    "dash_games" to listOf("LIBRARY GAMES", "JOGOS NA BIBLIOTECA", "JOGOS NA BIBLIOTECA", "JUEGOS EN BIBLIOTECA", "ИГР В БИБЛИОТЕКЕ", "登録済みゲーム"),
    "dash_usb" to listOf("CONNECTED DRIVES", "UNIDADES CONECTADAS", "UNIDADES LIGADAS", "UNIDADES CONECTADAS", "ПОДКЛЮЧЕННЫЕ ДИСКИ", "接続ドライブ"),
    "dash_size" to listOf("TOTAL LIBRARY SIZE", "TAMANHO DA BIBLIOTECA", "TAMANHO DA BIBLIOTECA", "TAMAÑO TOTAL", "ОБЩИЙ РАЗМЕР", "合計容量"),
    "dash_console" to listOf("CONSOLE PROFILE", "MEU CONSOLE PS2", "A MINHA CONSOLA PS2", "PERFIL CONSOLA", "ПРОФИЛЬ КОНСОЛИ", "本体プロファイル"),
    "dash_quick" to listOf("QUICK ACTIONS", "ATALHOS RÁPIDOS", "ATALHOS RÁPIDOS", "ACCIONES RÁPIDAS", "БЫСТРЫЕ ДЕЙСТВИЯ", "クイックアクション"),
    "dash_storage" to listOf("CONNECTED OPL STORAGE", "DISPOSITIVOS OPL CONECTADOS", "DISPOSITIVOS OPL LIGADOS", "UNIDADES OPL CONECTADAS", "ПОДКЛЮЧЕННЫЕ НАКОПИТЕЛИ OPL", "接続中のOPLストレージ"),
    "dash_no_usb" to listOf("Connect a FAT32 or exFAT USB drive to manage OPL games.", "Conecte um pendrive ou HD USB (FAT32 / exFAT) para gerenciar seus jogos do OPL.", "Ligue uma pen USB ou disco (FAT32 / exFAT) para gerir os seus jogos do OPL.", "Conecta una unidad USB FAT32 o exFAT para gestionar juegos OPL.", "Подключите USB-накопитель FAT32 или exFAT для управления играми OPL.", "FAT32またはexFATのUSBドライブを接続してOPLゲームを管理します。"),

    "lib_sub" to listOf("Manage your PS2 ISO/ZSO games, inspect IDs, configure GSM, or send to USB.", "Gerencie seus jogos ISO/ZSO, verifique IDs, ajuste GSM ou envie para o pendrive.", "Gira os seus jogos ISO/ZSO, verifique IDs, ajuste GSM ou envie para a pen USB.", "Gestiona tus juegos ISO/ZSO, revisa IDs, ajusta GSM o envía al USB.", "Управляйте играми ISO/ZSO, проверяйте ID, настраивайте GSM или копируйте на USB.", "ISO/ZSOゲームの管理、ID確認、GSM設定、USB転送を行います。"),
    "lib_scan" to listOf("+ SCAN FOLDER", "+ ESCANEAR PASTA", "+ VERIFICAR PASTA", "+ ESCANEAR CARPETA", "+ СКАНИРОВАТЬ ПАПКУ", "+ フォルダをスキャン"),
    "lib_add_iso" to listOf("+ ADD FILE", "+ ADICIONAR JOGO", "+ ADICIONAR JOGO", "+ AÑADIR JUEGO", "+ ДОБАВИТЬ ФАЙЛ", "+ ゲーム追加"),
    "lib_search" to listOf("Search game by title, ID, or region...", "Pesquisar jogo por nome, ID ou região...", "Pesquisar jogo por nome, ID ou região...", "Buscar juego por título, ID o región...", "Поиск по названию, ID или региону...", "タイトル・ID・リージョンで検索..."),
    "lib_empty" to listOf("No games in library yet. Click '+ SCAN FOLDER' to add your ISOs/ZSOs.", "Nenhum jogo na biblioteca ainda. Clique em '+ ESCANEAR PASTA' para adicionar suas ISOs.", "Nenhum jogo na biblioteca. Clique em '+ VERIFICAR PASTA' para adicionar as suas ISOs.", "No hay juegos en la biblioteca. Haz clic en '+ ESCANEAR CARPETA'.", "Библиотека пуста. Нажмите '+ СКАНИРОВАТЬ ПАПКУ' для добавления ISO.", "ライブラリにゲームがありません。「+ フォルダをスキャン」から追加してください。"),
    "lib_scan_done" to listOf("Scan complete!", "Escaneamento concluído!", "Verificação concluída!", "¡Escaneo completado!", "Сканирование завершено!", "スキャン完了！"),
    "lib_btn_close" to listOf("CLOSE", "FECHAR", "FECHAR", "CERRAR", "ЗАКРЫТЬ", "閉じる"),
    "lib_btn_test" to listOf("TEST ON PCSX2", "TESTAR NO PCSX2", "TESTAR NO PCSX2", "PROBAR EN PCSX2", "ТЕСТ В PCSX2", "PCSX2でテスト"),
    "lib_btn_inst" to listOf("INSTALL TO USB", "INSTALAR NO PENDRIVE", "INSTALAR NA PEN USB", "INSTALAR EN USB", "УСТАНОВИТЬ НА USB", "USBに転送"),
    "lib_btn_cfg" to listOf("OPL MODES / CFG", "MODOS OPL / CFG", "MODOS OPL / CFG", "MODOS OPL / CFG", "РЕЖИМЫ OPL / CFG", "OPLモード設定"),
    "lib_btn_rem" to listOf("REMOVE", "REMOVER", "REMOVER", "ELIMINAR", "УДАЛИТЬ", "削除"),
    "msg_remove_confirm" to listOf("Do you want to remove this game from the library view?", "Deseja remover este jogo da visualização da biblioteca?", "Deseja remover este jogo da biblioteca?", "¿Deseas eliminar este juego de la biblioteca?", "Удалить эту игру из списка библиотеки?", "このゲームをライブラリ表示から削除しますか？"),
    "cfg_succ" to listOf("Config saved successfully at:", "Configuração salva com sucesso em:", "Configuração guardada com sucesso em:", "Configuración guardada en:", "Конфигурация успешно сохранена в:", "設定が保存されました:"),

    "inst_sub" to listOf("Install single games, process a batch queue, or split >4GB ISOs for FAT32 drives.", "Instale jogos individuais, processe vários em fila ou divida ISOs >4GB para FAT32.", "Instale jogos individuais, processe uma fila ou divida ISOs >4GB para FAT32.", "Instala juegos individuales, procesa colas por lotes o divide ISOs >4GB para FAT32.", "Одиночная установка, пакетная очередь или разделение ISO >4 ГБ для FAT32.", "単体インストール、一括キュー処理、FAT32用4GB超ISO分割を統合。"),
    "inst_mode_single" to listOf("1-Click Install", "Instalação 1-Clique", "Instalação 1-Clique", "Instalación 1-Clic", "В 1 клик", "1クリック転送"),
    "inst_mode_batch" to listOf("Batch Queue", "Fila em Lote", "Fila por Lotes", "Cola por Lotes", "Очередь", "一括キュー"),
    "inst_mode_split" to listOf("USBUtil Split (FAT32)", "Dividir >4GB (USBUtil)", "Dividir >4GB (USBUtil)", "Dividir >4GB (USBUtil)", "USBUtil (FAT32)", "USBUtil分割"),
    "inst_step1" to listOf("1. Select ISO / Game File:", "1. Selecione o arquivo ISO / Jogo:", "1. Selecione o ficheiro ISO / Jogo:", "1. Seleccione archivo ISO / Juego:", "1. Выберите файл ISO / Игру:", "1. ISO / ゲームファイルを選択:"),
    "inst_step2" to listOf("2. Game Title (Max 32 chars):", "2. Nome do Jogo (Máx 32 caracteres):", "2. Nome do Jogo (Máx 32 caracteres):", "2. Nombre del Juego (Máx 32):", "2. Название игры (до 32 симв.):", "2. ゲーム名（最大32文字）:"),
    "inst_step3" to listOf("3. Target USB Drive / Folder:", "3. Dispositivo USB / Pasta de Destino:", "3. Dispositivo USB / Pasta de Destino:", "3. Unidad USB / Carpeta Destino:", "3. Целевой USB / Папка:", "3. 対象ドライブ / フォルダ:"),
    "inst_auto_art" to listOf("Automatically download cover art for OPL", "Baixar capa automaticamente para o OPL", "Descarregar capa automaticamente para o OPL", "Descargar carátula para OPL automáticamente", "Автоматически скачать обложку для OPL", "OPL用ジャケット画像を自動取得"),
    "inst_btn" to listOf("INSTALL GAME TO TARGET", "INICIAR INSTALAÇÃO NO DESTINO", "INICIAR INSTALAÇÃO NO DESTINO", "INSTALAR JUEGO", "УСТАНОВИТЬ ИГРУ", "ゲームをインストール"),
    "inst_ready" to listOf("Ready to install.", "Pronto para instalar.", "Pronto a instalar.", "Listo para instalar.", "Готов к установке.", "インストールの準備ができました。"),
    "inst_err_select" to listOf("Please select an ISO file and target folder/drive.", "Selecione o arquivo ISO e o destino.", "Selecione o ficheiro ISO e o destino.", "Seleccione el archivo ISO y el destino.", "Выберите файл ISO и папку назначения.", "ISOファイルと保存先を選択してください。"),
    "inst_err_nodrive" to listOf("No drive detected", "Nenhum pendrive detectado", "Nenhuma pen USB detetada", "Ningún USB detectado", "USB не обнаружен", "ドライブ未検出"),
    "inst_starting" to listOf("Starting installation...", "Iniciando instalação...", "A iniciar a instalação...", "Iniciando instalación...", "Запуск установки...", "インストールを開始中..."),
    "inst_done" to listOf("Installation completed successfully!", "Instalação concluída com sucesso!", "Instalação concluída com sucesso!", "¡Instalación completada con éxito!", "Установка успешно завершена!", "インストールが正常に完了しました！"),
    "inst_succ_msg" to listOf("Game installed successfully!", "Jogo instalado com sucesso!", "Jogo instalado com sucesso!", "¡Juego instalado con éxito!", "Игра успешно установлена!", "ゲームが正常にインストールされました！"),
    "inst_err_fail" to listOf("Installation failed:", "Falha na instalação:", "Falha na instalação:", "Fallo en la instalación:", "Ошибка установки:", "インストールに失敗しました:"),

    "batch_add" to listOf("+ ADD FILES", "+ ADICIONAR ISOS", "+ ADICIONAR ISOS", "+ AÑADIR ISOS", "+ ДОБАВИТЬ ФАЙЛЫ", "+ ファイル追加"),
    "batch_folder" to listOf("+ ADD FOLDER", "+ ADICIONAR PASTA", "+ ADICIONAR PASTA", "+ AÑADIR CARPETA", "+ ДОБАВИТЬ ПАПКУ", "+ フォルダ追加"),
    "batch_clear" to listOf("CLEAR", "LIMPAR", "LIMPAR", "LIMPIAR", "ОЧИСТИТЬ", "クリア"),
    "batch_start" to listOf("PROCESS ENTIRE QUEUE", "INSTALAR TODA A FILA", "INSTALAR TODA A FILA", "PROCESAR TODA LA COLA", "УСТАНОВИТЬ ВСЮ ОЧЕРЕДЬ", "キューを一括インストール"),
    "batch_empty" to listOf("Queue is empty. Add ISO/ZSO files or folders above.", "Fila vazia. Adicione arquivos ISO/ZSO ou pastas acima.", "Fila vazia. Adicione ficheiros ISO/ZSO ou pastas acima.", "Cola vacía. Agregue archivos o carpetas arriba.", "Очередь пуста. Добавьте файлы или папки выше.", "キューは空です。上部のボタンからファイルまたはフォルダを追加してください。"),
    "batch_warn_empty" to listOf("Please add games to the queue first.", "Adicione jogos à fila primeiro.", "Adicione jogos à fila primeiro.", "Agregue juegos a la cola primero.", "Сначала добавьте игры в очередь.", "最初にキューにゲームを追加してください。"),
    "batch_err_nodrive" to listOf("Please select a valid target folder or drive.", "Selecione uma pasta ou unidade de destino válida.", "Selecione uma pasta ou unidade de destino válida.", "Seleccione una carpeta o unidad válida.", "Выберите целевую папку или диск.", "有効な保存先フォルダまたはドライブを選択してください。"),
    "batch_done_title" to listOf("Batch Complete", "Fila Finalizada", "Fila Finalizada", "Cola Completada", "Очередь завершена", "一括処理完了"),
    "batch_done_msg" to listOf("All queued games have been processed!", "Todos os jogos da fila foram processados!", "Todos os jogos da fila foram processados!", "¡Todos los juegos han sido procesados!", "Все игры из очереди успешно обработаны!", "キュー内のすべてのゲームが処理されました！"),

    "usb_sub" to listOf("Manage OPL folder structure, verify MD5/SHA-1 hashes, and fix USB game fragmentation.", "Gerencie pastas do OPL, verifique integridade MD5/SHA-1 e corrija fragmentação (Anti-Tela Preta).", "Gira pastas do OPL, verifique hashes MD5/SHA-1 e corrija a fragmentação USB (Anti-Ecrã Preto).", "Gestiona carpetas OPL, verifica hashes y repara la fragmentación USB (Anti-Pantalla Negra).", "Структура папок OPL, проверка MD5/SHA-1 и дефрагментация игр (защита от черного экрана).", "OPLフォルダ管理、ハッシュ検証、USB断片化の解消（ブラックスクリーン対策）。"),
    "usb_mode_drives" to listOf("OPL Drives & Folders", "Unidades & Estrutura OPL", "Unidades & Estrutura OPL", "Unidades y Carpetas OPL", "Диски и папки OPL", "ドライブ＆OPL構造"),
    "usb_mode_defrag" to listOf("Anti-Black Screen (Defrag & Hash)", "Anti-Tela Preta (Fragmentação & Hash)", "Anti-Ecrã Preto (Fragmentação & Hash)", "Anti-Pantalla Negra (Defrag y Hash)", "Дефрагментация и Хеш", "断片化チェック＆最適化"),
    "usb_ref" to listOf("REFRESH", "ATUALIZAR", "ATUALIZAR", "ACTUALIZAR", "ОБНОВИТЬ", "更新"),
    "usb_fix_btn" to listOf("CREATE / FIX OPL FOLDERS", "CRIAR / REPARAR PASTAS OPL", "CRIAR / REPARAR PASTAS OPL", "CREAR CARPETAS OPL", "СОЗДАТЬ ПАПКИ OPL", "OPLフォルダを作成・修復"),
    "usb_fix_done" to listOf("OPL folders verified & created!", "Estrutura de pastas do OPL criada/verificada com sucesso!", "Estrutura de pastas do OPL criada/verificada com sucesso!", "¡Carpetas OPL verificadas con éxito!", "Папки OPL успешно созданы!", "OPLフォルダ構造を作成・確認しました！"),
    "notif_usb_connected" to listOf("USB Device Connected", "Dispositivo USB Conectado", "Dispositivo USB Ligado", "Dispositivo USB Conectado", "USB-накопитель подключен", "USBデバイスが接続されました"),
    "defrag_scan_btn" to listOf("SCAN FRAGMENTATION", "ANALISAR FRAGMENTAÇÃO", "ANALISAR FRAGMENTAÇÃO", "ANALIZAR FRAGMENTACIÓN", "ПРОВЕРИТЬ ФРАГМЕНТАЦИЮ", "断片化をスキャン"),
    "defrag_fix_one" to listOf("OPTIMIZE SELECTED", "DESFRAGMENTAR SELECIONADO", "DESFRAGMENTAR SELECIONADO", "OPTIMIZAR SELECCIONADO", "ОПТИМИЗИРОВАТЬ ВЫБРАННЫЙ", "選択項目を最適化"),
    "defrag_fix_all" to listOf("OPTIMIZE ALL", "OTIMIZAR TODOS", "OTIMIZAR TODOS", "OPTIMIZAR TODOS", "ОПТИМИЗИРОВАТЬ ВСЕ", "ファイルを一括最適化"),
    "defrag_hash_btn" to listOf("VERIFY HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "VERIFICAR HASH (MD5/SHA1)", "ПРОВЕРИТЬ ХЕШ (MD5/SHA1)", "ハッシュ検証 (MD5/SHA1)"),
    "defrag_ok" to listOf("CONTIGUOUS (1 Frag)", "ÍNTEGRO (1 Frag)", "ÍNTEGRO (1 Frag)", "ÓPTIMO (1 Frag)", "ЦЕЛЬНЫЙ (1 фрагм.)", "連続領域 (断片なし)"),
    "defrag_bad" to listOf("FRAGMENTED ({n} Frags - Black Screen Risk!)", "FRAGMENTADO ({n} Frags - Risco Tela Preta!)", "FRAGMENTADO ({n} Frags - Risco Ecrã Preto!)", "FRAGMENTADO ({n} Frags - ¡Riesgo!)", "ФРАГМЕНТИРОВАН ({n} фрагм.!)", "断片化 ({n}個 - 起動不良の恐れ)"),
    "defrag_empty" to listOf("Select a drive or OPL folder and click Scan to inspect game extents.", "Selecione o pendrive/pasta OPL acima e clique em Analisar Fragmentação.", "Selecione a pen USB/pasta OPL acima e clique em Analisar Fragmentação.", "Selecciona la unidad o carpeta y haz clic en Analizar Fragmentación.", "Выберите папку OPL выше и нажмите Проверить фрагментацию.", "フォルダを選択して「断片化をスキャン」をクリックしてください。"),
    "defrag_done" to listOf("Optimization finished! Contiguous clusters rewritten.", "Otimização concluída! Arquivo regravado em blocos contínuos.", "Otimização concluída! Ficheiro regravado em blocos contínuos.", "¡Optimización completada en bloques contiguos!", "Оптимизация завершена! Кластеры перезаписаны последовательно.", "最適化が完了しました！連続クラスタとして再配置されました。"),

    "opl_cfg_sub" to listOf("Configure per-game OPL Compatibility Modes (1–6), DMA, GSM HD Upscaling, and Widescreen.", "Configure Modos de Compatibilidade (1 a 6), DMA, GSM (480p/720p/1080i) e Widescreen por jogo.", "Configure Modos de Compatibilidade (1 a 6), DMA, GSM (480p/720p/1080i) e Widescreen por jogo.", "Configura Modos OPL (1 a 6), DMA, GSM HD y Widescreen para cada juego.", "Настройка режимов совместимости OPL (1–6), DMA, GSM и широкоэкранного режима.", "ゲーム別のOPL互換モード(1〜6)、DMA、GSM解像度、ワイド画面を設定します。"),
    "opl_target_root" to listOf("OPL Drive / Folder:", "Pendrive / Pasta do OPL:", "Pen USB / Pasta do OPL:", "Unidad / Carpeta OPL:", "Диск / Папка OPL:", "OPLドライブ / フォルダ:"),
    "opl_game_sel" to listOf("Detected Game:", "Jogo Detectado:", "Jogo Detetado:", "Juego Detectado:", "Обнаруженная игра:", "対象ゲーム:"),
    "opl_preset_lbl" to listOf("Community Fix Preset:", "Preset de Correção Rápida:", "Predefinição de Correção:", "Preset de Compatibilidad:", "Готовый пресет:", "互換プリセット:"),
    "opl_modes_hdr" to listOf("OPL COMPATIBILITY MODES (MODES 1–6)", "MODOS DE COMPATIBILIDADE DO OPL (1 A 6)", "MODOS DE COMPATIBILIDADE DO OPL (1 A 6)", "MODOS DE COMPATIBILIDAD OPL (1 A 6)", "РЕЖИМЫ СОВМЕСТИМОСТИ OPL (1–6)", "OPL互換性モード (モード1〜6)"),
    "opl_m1" to listOf("Mode 1 — Accurate Reads (Fixes audio/loading glitches)", "Modo 1 — Leituras Precisas (Corrige falhas de áudio/loading)", "Modo 1 — Leituras Precisas (Corrige falhas de áudio/loading)", "Modo 1 — Lecturas Precisas (Corrige audio/carga)", "Режим 1 — Точное чтение (исправляет звук/загрузку)", "モード1 — 正確な読み込み（音声・ロード不具合修正）"),
    "opl_m2" to listOf("Mode 2 — Synchronous Mode (Fixes freezes in cutscenes)", "Modo 2 — Modo Síncrono (Evita travamentos em cutscenes)", "Modo 2 — Modo Síncrono (Evita bloqueios em cutscenes)", "Modo 2 — Modo Síncrono (Evita cuelgues en videos)", "Режим 2 — Синхронный режим (против зависаний)", "モード2 — 同期モード（ムービーフリーズ対策）"),
    "opl_m3" to listOf("Mode 3 — Unhook Syscalls (Fixes black screen after boot)", "Modo 3 — Desvincular Syscalls (Corrige tela preta pós-boot)", "Modo 3 — Desvincular Syscalls (Corrige ecrã preto pós-boot)", "Modo 3 — Desvincular Syscalls (Corrige pantalla negra)", "Режим 3 — Сброс Syscalls (против черного экрана)", "モード3 — Syscall解除（起動直後の暗転対策）"),
    "opl_m4" to listOf("Mode 4 — Skip Videos / PSS (Fixes FMV stutter on USB)", "Modo 4 — Pular Vídeos PSS (Evita engasgos em CGs via USB)", "Modo 4 — Saltar Vídeos PSS (Evita lentidão em CGs via USB)", "Modo 4 — Saltar Videos PSS (Fluidez en USB)", "Режим 4 — Пропуск видео PSS (для медленных USB)", "モード4 — PSSムービースキップ（USB再生カクつき対策）"),
    "opl_m5" to listOf("Mode 5 — Emulate DVD-DL (For DVD9 games like GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para jogos DVD9 como GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para jogos DVD9 como GoW II / GT4)", "Modo 5 — Emular DVD-DL (Para juegos DVD9: GoW II / GT4)", "Режим 5 — Эмуляция DVD-DL (для игр DVD9)", "モード5 — DVD-DLエミュレート（GoW2・GT4等のDVD9用）"),
    "opl_m6" to listOf("Mode 6 — Disable IGR (In-Game Reset compatibility)", "Modo 6 — Desativar IGR (Corrige jogos incompatíveis com Reset)", "Modo 6 — Desativar IGR (Corrige incompatibilidade com Reset)", "Modo 6 — Desactivar IGR (Reinicio en juego)", "Режим 6 — Отключить IGR (совместимость)", "モード6 — IGR無効化（ゲーム内リセット競合回避）"),
    "opl_gsm_hdr" to listOf("GSM VIDEO UPSCALER & WIDESCREEN", "VÍDEO GSM, WIDESCREEN & DMA", "VÍDEO GSM, WIDESCREEN & DMA", "VIDEO GSM, WIDESCREEN Y DMA", "ВИДЕО GSM, 16:9 И DMA", "GSM映像出力・ワイド画面・DMA"),
    "opl_enable_gsm" to listOf("Enable GSM Video Override (\$EnableGSM)", "Ativar Forçamento de Vídeo GSM (\$EnableGSM)", "Ativar Forçamento de Vídeo GSM (\$EnableGSM)", "Activar Video GSM (\$EnableGSM)", "Включить GSM видео (\$EnableGSM)", "GSM映像強制出力を有効化 (\$EnableGSM)"),
    "opl_gsm_vmode" to listOf("Target GSM Video Mode:", "Resolução / Sistema GSM:", "Resolução / Sistema GSM:", "Modo de Video GSM:", "Видеорежим GSM:", "GSM出力解像度モード:"),
    "opl_field_fix" to listOf("GSM Field Flipping / VSync Fix", "Correção de Campo Entrelaçado (Field Fix)", "Correção de Campo Entrelaçado (Field Fix)", "Corrección de Campo GSM", "Исправление полей GSM", "GSMフィールド反転補正"),
    "opl_wide_chk" to listOf("Enable PS2RD Widescreen / Cheats (\$EnableCheat + 16:9 Flag)", "Ativar Flag Widescreen 16:9 + PS2RD (\$EnableCheat)", "Ativar Flag Widescreen 16:9 + PS2RD (\$EnableCheat)", "Activar Widescreen 16:9 + PS2RD (\$EnableCheat)", "Включить 16:9 Widescreen + PS2RD (\$EnableCheat)", "16:9ワイド設定＆PS2RD有効化 (\$EnableCheat)"),
    "opl_dma_lbl" to listOf("Transfer DMA Mode (HDD/SMB):", "Modo de Transferência DMA:", "Modo de Transferência DMA:", "Modo DMA:", "Режим DMA:", "DMA転送モード:"),
    "opl_load_btn" to listOf("LOAD EXISTING .CFG", "CARREGAR .CFG", "CARREGAR .CFG", "CARGAR .CFG", "ЗАГРУЗИТЬ .CFG", "既存.CFG読込"),
    "opl_save_btn" to listOf("SAVE GAME .CFG TO OPL", "SALVAR .CFG NO OPL", "GUARDAR .CFG NO OPL", "GUARDAR .CFG EN OPL", "СОХРАНИТЬ .CFG В OPL", "OPL用.CFGを保存"),

    "pops_sub" to listOf("Converts PS1 .CUE/.BIN discs into POPStarter .VCD format and saves directly to your Downloads folder.", "Converte jogos de PS1 (.BIN/.CUE) para o formato .VCD do POPStarter e salva na pasta escolhida (padrão: Downloads).", "Converte jogos PS1 (.BIN/.CUE) para o formato .VCD do POPStarter e guarda na pasta escolhida.", "Convierte juegos de PS1 (.BIN/.CUE) a formato .VCD de POPStarter.", "Конвертирует диски PS1 (.BIN/.CUE) в формат .VCD (POPStarter).", "PS1の.BIN/.CUEイメージをPOPStarter用.VCDに変換します。"),
    "pops_src" to listOf("Select PS1 .CUE or .BIN Image:", "Selecione o arquivo .CUE ou .BIN de PS1:", "Selecione o ficheiro .CUE ou .BIN de PS1:", "Selecciona imagen .CUE o .BIN de PS1:", "Выберите образ PS1 (.CUE или .BIN):", "PS1の.CUEまたは.BINファイルを選択:"),
    "pops_name" to listOf("Output .VCD Filename:", "Nome do arquivo .VCD:", "Nome do ficheiro .VCD:", "Nombre del archivo .VCD:", "Имя файла .VCD:", "出力.VCDファイル名:"),
    "pops_dest_note" to listOf("Output Destination Folder (Default: Downloads):", "Pasta de Destino (Padrão: Downloads):", "Pasta de Destino (Padrão: Downloads):", "Carpeta de Destino:", "Папка сохранения:", "保存先フォルダ:"),
    "pops_btn" to listOf("CONVERT TO .VCD", "CONVERTER PARA .VCD", "CONVERTER PARA .VCD", "CONVERTIR A .VCD", "КОНВЕРТИРОВАТЬ В .VCD", ".VCDに変換"),
    "pops_done" to listOf("PS1 .VCD created successfully!", "Arquivo .VCD criado com sucesso!", "Ficheiro .VCD criado com sucesso!", "¡Archivo .VCD creado con éxito!", "Файл .VCD успешно создан!", ".VCDファイルを作成しました！"),

    "patch_sub" to listOf("Apply permanent 16:9 Widescreen (.pnach or auto), PAL 50Hz ➔ NTSC 60Hz video fix, IPS patches, and ESR unlock.", "Aplique Widescreen 16:9 definitivo, conversão PAL (50Hz) ➔ NTSC (60Hz), traduções IPS e desbloqueio ESR.", "Aplique Widescreen 16:9 definitivo, conversão PAL (50Hz) ➔ NTSC (60Hz), patches IPS e desbloqueio ESR.", "Aplica Widescreen 16:9 permanente, conversión PAL ➔ NTSC 60Hz, parches IPS y desbloqueo ESR.", "Постоянный патч 16:9 Widescreen, конвертер PAL ➔ NTSC 60 Гц, IPS патчи и снятие защиты ESR.", "恒久的な16:9ワイド化、PAL➔NTSC(60Hz)変換、IPSパッチ、ESRリージョン解除をISOへ直接適用します。"),
    "patch_iso" to listOf("1. Source PS2 ISO Image:", "1. Imagem ISO Original de PS2:", "1. Imagem ISO Original de PS2:", "1. Imagen ISO Original de PS2:", "1. Исходный образ ISO PS2:", "1. 元のPS2 ISOイメージ:"),
    "patch_out" to listOf("2. Output Patched ISO:", "2. Salvar Nova ISO Modificada Como:", "2. Guardar Nova ISO Modificada Como:", "2. Guardar ISO Modificada Como:", "2. Куда сохранить новый ISO:", "2. パッチ適用後のISO保存先:"),
    "patch_file" to listOf("Optional Patch (.IPS or PCSX2 .PNACH):", "Patch Opcional (.IPS ou Widescreen .PNACH):", "Patch Opcional (.IPS ou Widescreen .PNACH):", "Parche Opcional (.IPS o .PNACH):", "Доп. патч (.IPS или .PNACH):", "追加パッチ（.IPS または .PNACH 任意）:"),
    "patch_wide" to listOf("Permanent Widescreen 16:9 Patch (ELF Aspect / .pnach injection)", "Patch Permanente Widescreen 16:9 (Injeção direta no ELF da ISO)", "Patch Permanente Widescreen 16:9 (Injeção direta no ELF da ISO)", "Parche Permanente Widescreen 16:9 (Inyección ELF)", "Постоянный патч Widescreen 16:9 (в ELF образа)", "恒久16:9ワイドスクリーン化パッチ（ELF直接書換）"),
    "patch_ntsc" to listOf("Convert Video PAL (50Hz) ➔ NTSC (60Hz) in Boot ELF", "Converter Vídeo PAL (50Hz) ➔ NTSC (60Hz) no ELF Principal", "Converter Vídeo PAL (50Hz) ➔ NTSC (60Hz) no ELF Principal", "Convertir Video PAL (50Hz) ➔ NTSC (60Hz) en ELF", "Конвертировать видео PAL (50 Гц) ➔ NTSC (60 Гц)", "映像方式をPAL(50Hz)からNTSC(60Hz)へ恒久変換"),
    "patch_reg" to listOf("Remove Region Protection (ESR Disc Signature)", "Remover Trava de Região (Assinatura ESR)", "Remover Bloqueio de Região (Assinatura ESR)", "Quitar Bloqueo de Región (ESR)", "Снять региональную защиту (ESR)", "リージョンロック解除 (ESR署名)"),
    "patch_btn" to listOf("BUILD PATCHED ISO", "GERAR ISO MODIFICADA", "GERAR ISO MODIFICADA", "GENERAR ISO PARCHEADA", "СОЗДАТЬ ПРОПАТЧЕННЫЙ ISO", "パッチ適用ISOを生成"),
    "patch_success" to listOf("ISO patched successfully!", "ISO modificada com sucesso!", "ISO modificada com sucesso!", "¡ISO parcheada con éxito!", "Образ ISO успешно пропатчен!", "ISOへのパッチ適用が完了しました！"),

    "art_title" to listOf("OPL Artwork Downloader", "Capas & Artes do OPL", "Capas & Artes do OPL", "Carátulas y Artes OPL", "Загрузчик графики OPL", "OPLアートダウンローダー"),
    "art_desc" to listOf("Download full OPL art kits (Front/Back Cover, Disc, Background, Screenshot, Logo) with live preview.", "Baixe o kit completo de artes do OPL (Capa, Verso, Disco, Fundo, Print e Logo) com prévia visual.", "Descarregue o kit completo de artes do OPL (Capa, Verso, Disco, Fundo, Captura e Logo) com pré-visualização.", "Descarga el kit completo de artes OPL (Carátula, Reverso, Disco, Fondo, Captura, Logo) con vista previa.", "Полный набор графики OPL (обложки, диск, фон, скриншот, логотип) с предпросмотром.", "OPL用フルアートキット（表紙・裏面・ディスク・背景・スクショ・ロゴ）を一括取得＆プレビュー。"),
    "art_scan" to listOf("1. Scan Games", "1. Escanear Jogos", "1. Verificar Jogos", "1. Escanear Juegos", "1. Сканировать игры", "1. ゲーム検出"),
    "art_dl" to listOf("2. Download Selected Arts", "2. Baixar Kit de Artes", "2. Descarregar Artes", "2. Descargar Kit de Artes", "2. Скачать выбранные арты", "2. 選択アートを一括取得"),
    "art_preview_hdr" to listOf("Artwork Preview", "Pré-visualização das Artes", "Pré-visualização das Artes", "Vista Previa de Artes", "Предпросмотр графики", "アートワーク・プレビュー"),
    "art_cov" to listOf("Front Cover (_COV)", "Capa Frontal (_COV)", "Capa Frontal (_COV)", "Portada (_COV)", "Обложка (_COV)", "表面カバー (_COV)"),
    "art_cov2" to listOf("Back Cover (_COV2)", "Capa Traseira (_COV2)", "Capa Traseira (_COV2)", "Contraportada (_COV2)", "Задняя обложка (_COV2)", "裏面カバー (_COV2)"),
    "art_disc" to listOf("Disc Icon (_DISC)", "Disco / Mídia (_DISC)", "Disco / Multimédia (_DISC)", "Disco (_DISC)", "Диск (_DISC)", "ディスク画像 (_DISC)"),
    "art_bg" to listOf("Background (_BG)", "Plano de Fundo (_BG)", "Plano de Fundo (_BG)", "Fondo (_BG)", "Фон (_BG)", "背景画像 (_BG)"),
    "art_scr" to listOf("Screenshot (_SCR)", "Screenshot (_SCR)", "Captura (_SCR)", "Captura (_SCR)", "Скриншот (_SCR)", "スクリーンショット (_SCR)"),
    "art_lgo" to listOf("Game Logo (_LGO)", "Logo do Jogo (_LGO)", "Logótipo (_LGO)", "Logo (_LGO)", "Логотип (_LGO)", "タイトルロゴ (_LGO)"),
    "art_no_img" to listOf("No local image yet", "Sem imagem local", "Sem imagem local", "Sin imagen local", "Нет изображения", "画像なし"),
    "art_done" to listOf("Artwork kit download completed!", "Download do kit de artes concluído!", "Descarregamento do kit de artes concluído!", "¡Descarga de artes completada!", "Загрузка графики завершена!", "アートキットのダウンロードが完了しました！"),

    "mc_sub" to listOf("Manage PS2 saves (.psu import/export) and convert between PCSX2 (.ps2 ECC) and OPL VMC (.bin).", "Gerencie saves de PS2 (.psu) e converta cartões entre PCSX2 (.ps2 com ECC) e VMC do OPL (.bin).", "Gira gravações PS2 (.psu) e converta cartões entre PCSX2 (.ps2 com ECC) e VMC do OPL (.bin).", "Gestiona partidas PS2 (.psu) y convierte tarjetas entre PCSX2 (.ps2) y VMC de OPL (.bin).", "Управление сохранениями PS2 (.psu) и конвертация карт между PCSX2 (.ps2) и OPL VMC (.bin).", "PS2セーブデータ(.psu)の管理と、PCSX2(.ps2)⇄OPL VMC(.bin)の相互変換・新規作成。"),
    "mc_mode_exp" to listOf("Save Explorer (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Explorador de Saves (.ps2 / .bin)", "Проводник сохранений", "セーブデータ管理"),
    "mc_mode_conv" to listOf("Converter & VMC Creator", "Conversor & Criador de VMC", "Conversor & Criador de VMC", "Conversor y Creador VMC", "Конвертер и создание VMC", "変換＆VMC新規作成"),
    "mc_open_card" to listOf("OPEN CARD (.PS2 / .BIN)", "ABRIR CARTÃO (.PS2 / .BIN)", "ABRIR CARTÃO (.PS2 / .BIN)", "ABRIR TARJETA (.PS2 / .BIN)", "ОТКРЫТЬ КАРТУ (.PS2/.BIN)", "カードを開く (.PS2/.BIN)"),
    "mc_find_pcsx2" to listOf("DEFAULT MEMCARDS FOLDER", "PASTA MEMCARDS PADRÃO", "PASTA MEMCARDS PADRÃO", "CARPETA MEMCARDS", "ПАПКА КАРТ", "カードフォルダ"),
    "mc_export_psu" to listOf("EXPORT SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "EXPORTAR SAVE (.PSU)", "ЭКСПОРТ (.PSU)", "セーブ書き出し (.PSU)"),
    "mc_import_psu" to listOf("IMPORT SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "IMPORTAR SAVE (.PSU)", "ИМПОРТ (.PSU)", "セーブ取り込み (.PSU)"),
    "mc_del_save" to listOf("DELETE SAVE", "EXCLUIR SAVE", "ELIMINAR SAVE", "ELIMINAR SAVE", "УДАЛИТЬ", "セーブ削除"),
    "mc_empty_card" to listOf("No saves found on this Memory Card (or no card opened yet).", "Nenhum save encontrado neste Memory Card (ou nenhum cartão aberto).", "Nenhum save encontrado neste Cartão de Memória.", "No se encontraron partidas en esta tarjeta.", "Сохранения не найдены (или карта не открыта).", "セーブデータが見つからないか、カードが開かれていません。"),
    "mc_conv_hdr" to listOf("CONVERT PCSX2 (.PS2 ECC) ⇄ OPL VMC (.BIN RAW)", "CONVERTER PCSX2 (.PS2 ECC) ⇄ VMC DO OPL (.BIN)", "CONVERTER PCSX2 (.PS2 ECC) ⇄ VMC DO OPL (.BIN)", "CONVERTIR PCSX2 (.PS2) ⇄ OPL VMC (.BIN)", "КОНВЕРТЕР PCSX2 (.PS2) ⇄ OPL VMC (.BIN)", "PCSX2 (.PS2) ⇄ OPL VMC (.BIN) フォーマット変換"),
    "mc_conv_btn" to listOf("CONVERT MEMORY CARD", "CONVERTER CARTÃO AGORA", "CONVERTER CARTÃO AGORA", "CONVERTIR TARJETA", "КОНВЕРТИРОВАТЬ КАРТУ", "メモリーカードを変換"),
    "mc_new_hdr" to listOf("CREATE BLANK FORMATTED MEMORY CARD / VMC", "CRIAR NOVO MEMORY CARD / VMC FORMATADO", "CRIAR NOVO CARTÃO / VMC FORMATADO", "CREAR NUEVA TARJETA / VMC FORMATEADA", "СОЗДАТЬ НОВУЮ ОТФОРМАТИРОВАННУЮ КАРТУ", "フォーマット済み新規メモリーカード / VMC作成"),
    "mc_new_btn" to listOf("CREATE NEW CARD", "CRIAR CARTÃO FORMATADO", "CRIAR CARTÃO FORMATADO", "CREAR TARJETA", "СОЗДАТЬ КАРТУ", "新規カードを作成"),

    "burn_title" to listOf("DISC BURN ENGINE", "GRAVAÇÃO DE DVD", "GRAVAÇÃO DE DVD", "GRABACIÓN DE DVD", "ПРОЖИГ DVD ДИСКОВ", "DVD書き込みエンジン"),
    "burn_iso" to listOf("1. Select ISO Image:", "1. Selecione a Imagem ISO:", "1. Selecione a Imagem ISO:", "1. Selecciona la Imagen ISO:", "1. Выберите образ ISO:", "1. ISOイメージを選択:"),
    "burn_drv" to listOf("2. Optical Writer Drive:", "2. Gravador de DVD Óptico:", "2. Gravador de DVD Óptico:", "2. Grabadora de DVD:", "2. Привод для записи диска:", "2. 光学書き込みドライブ:"),
    "burn_spd" to listOf("3. Burning Speed:", "3. Velocidade de Gravação:", "3. Velocidade de Gravação:", "3. Velocidad de Grabación:", "3. Скорость записи:", "3. 書き込み速度:"),
    "burn_btn" to listOf("BURN DISC NOW", "GRAVAR DISCO AGORA", "GRAVAR DISCO AGORA", "GRABAR DISCO AHORA", "ЗАПИСАТЬ ДИСК СЕЙЧАС", "今すぐディスクを書き込む"),
    "burn_ready" to listOf("Ready to burn disc.", "Pronto para gravação.", "Pronto para gravação.", "Listo para grabar.", "Готов к записи.", "書き込み準備完了。"),
    "burn_no_drives" to listOf("No optical burner detected", "Nenhum gravador de DVD/CD detectado", "Nenhum gravador de DVD/CD detetado", "No se detectó grabadora de DVD/CD", "Оптический привод не обнаружен", "光学ドライブが検出されませんでした"),
    "burn_err_nomedia" to listOf("No optical recorder drive detected on this device.", "Nenhum gravador de DVD óptico conectado a este dispositivo.", "Nenhum gravador de DVD óptico detetado neste dispositivo.", "No se detectó grabadora de DVD en este dispositivo.", "Оптический привод не обнаружен.", "光学書き込みドライブが検出されませんでした。"),
    "burn_err_select_iso" to listOf("Select an ISO file first.", "Selecione o arquivo ISO primeiro.", "Selecione o ficheiro ISO primeiro.", "Seleccione un archivo ISO.", "Выберите файл ISO.", "ISOファイルを選択してください。"),

    "emu_sel" to listOf("SELECT GAME TO TEST ON EMULATOR", "SELECIONE UM JOGO PARA TESTAR NO EMULADOR", "SELECIONE UM JOGO PARA TESTAR NO EMULADOR", "SELECCIONA UN JUEGO PARA PROBAR", "ВЫБЕРИТЕ ИГРУ ДЛЯ ТЕСТА", "テストするゲームを選択"),
    "emu_btn" to listOf("LAUNCH PS2 EMULATOR", "INICIAR EMULADOR PS2", "INICIAR EMULADOR PS2", "INICIAR EMULADOR PS2", "ЗАПУСТИТЬ ЭМУЛЯТОР PS2", "PS2エミュレータ起動"),
    "emu_browse_iso" to listOf("OR TEST EXTERNAL ISO...", "OU TESTAR ISO AVULSA...", "OU TESTAR ISO EXTERNA...", "O PROBAR ISO EXTERNA...", "ИЛИ ВЫБРАТЬ ДРУГОЙ ISO...", "外部ISOを直接起動..."),
    "emu_info" to listOf("Test your PS2 ISOs directly with installed PS2 emulators (AetherSX2 / NetherSX2 / PCSX2).", "Teste suas ISOs diretamente com seu emulador de PS2 instalado (AetherSX2 / NetherSX2).", "Teste as suas ISOs diretamente com o emulador PS2 instalado.", "Prueba tus ISOs directamente con tu emulador PS2.", "Тестируйте образы ISO через установленный эмулятор PS2.", "インストール済みのPS2エミュレータでISOを直接テストします。"),

    "iso_mode_ext" to listOf("Extract ISO", "Extrair ISO", "Extrair ISO", "Extraer ISO", "Извлечь ISO", "ISO展開"),
    "iso_mode_rep" to listOf("Repack Folder ➔ ISO", "Reempacotar ➔ ISO", "Reempacotar ➔ ISO", "Reempaquetar ➔ ISO", "Собрать в ISO", "フォルダ➔ISO再構築"),
    "iso_mode_zso" to listOf("Compress ZSO", "Comprimir ZSO", "Comprimir ZSO", "Comprimir ZSO", "Сжать в ZSO", "ZSO圧縮"),
    "iso_mode_bin" to listOf("BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO", "BIN ➔ ISO変換"),
    "iso_file" to listOf("Source File or Folder:", "Arquivo ou Pasta de Origem:", "Ficheiro ou Pasta de Origem:", "Archivo o Carpeta de Origen:", "Исходный файл / папка:", "ソースファイル / フォルダ:"),
    "iso_out" to listOf("Output Destination (Save Anywhere):", "Local de Saída / Destino (Salve onde quiser):", "Local de Saída / Destino:", "Destino de Salida:", "Куда сохранить:", "出力先:"),
    "iso_zso_lvl" to listOf("ZSO Compression Mode:", "Modo de Compressão ZSO:", "Modo de Compressão ZSO:", "Modo de Compresión ZSO:", "Режим сжатия ZSO:", "ZSO圧縮モード:"),
    "iso_btn_ext" to listOf("START EXTRACTION", "INICIAR EXTRAÇÃO", "INICIAR EXTRAÇÃO", "INICIAR EXTRACCIÓN", "НАЧАТЬ ИЗВЛЕЧЕНИЕ", "展開を開始"),
    "iso_btn_rep" to listOf("BUILD ISO FROM FOLDER", "GERAR ISO DA PASTA", "GERAR ISO DA PASTA", "CREAR ISO DESDE CARPETA", "СОБРАТЬ ОБРАЗ ISO", "ISOを再構築"),
    "iso_btn_zso" to listOf("COMPRESS TO ZSO", "COMPRIMIR PARA ZSO", "COMPRIMIR PARA ZSO", "COMPRIMIR A ZSO", "СЖАТЬ В ZSO", "ZSOへ圧縮"),
    "iso_btn_bin" to listOf("CONVERT BIN TO ISO", "CONVERTER BIN PARA ISO", "CONVERTER BIN PARA ISO", "CONVERTIR BIN A ISO", "КОНВЕРТИРОВАТЬ BIN В ISO", "BINをISOに変換"),
    "iso_succ" to listOf("Process completed successfully!", "Processo concluído com sucesso!", "Processo concluído com sucesso!", "¡Proceso completado!", "Процесс успешно завершен!", "処理が正常に完了しました！"),
    "iso_empty" to listOf("Please select source and destination paths.", "Selecione a origem e o destino primeiro.", "Selecione a origem e o destino primeiro.", "Seleccione origen y destino.", "Укажите пути источника и назначения.", "ソースと出力先を指定してください。"),

    "util_iso" to listOf("Original ISO Image (>4GB):", "Imagem ISO Original (>4GB):", "Imagem ISO Original (>4GB):", "Imagen ISO Original (>4GB):", "Оригинальный образ ISO (>4 ГБ):", "元のISOイメージ (>4GB):"),
    "util_dst" to listOf("Target FAT32 Drive / Folder:", "Unidade FAT32 / Pasta de Destino:", "Unidade FAT32 / Pasta de Destino:", "Carpeta / USB FAT32 Destino:", "Целевая папка / USB FAT32:", "対象FAT32ドライブ / フォルダ:"),
    "util_name" to listOf("Game Title (Max 32 chars):", "Nome do Jogo (Máx 32 caracteres):", "Nome do Jogo (Máx 32 caracteres):", "Nombre del Juego (Máx 32):", "Название игры (до 32 симв.):", "ゲーム名（最大32文字）:"),
    "util_btn" to listOf("SPLIT & GENERATE UL.CFG", "DIVIDIR E GERAR UL.CFG", "DIVIDIR E GERAR UL.CFG", "DIVIDIR Y CREAR UL.CFG", "РАЗДЕЛИТЬ И СОЗДАТЬ UL.CFG", "分割してUL.CFGを生成"),
    "util_succ" to listOf("Game split successfully for OPL FAT32!", "Jogo dividido com sucesso para OPL (FAT32)!", "Jogo dividido com sucesso para OPL (FAT32)!", "¡Juego dividido con éxito para FAT32!", "Игра успешно разделена для FAT32!", "OPL FAT32用に分割が完了しました！"),

    "disc_drv" to listOf("Disc Image / Optical Source:", "Imagem de Disco / Leitor Óptico:", "Imagem de Disco / Leitor Óptico:", "Imagen de Disco / Lector:", "Образ диска / Привод:", "ディスクイメージ / ドライブ:"),
    "disc_btn" to listOf("ANALYZE DISC / IMAGE", "ANALISAR DISCO / IMAGEM", "ANALISAR DISCO / IMAGEM", "ANALIZAR DISCO", "АНАЛИЗИРОВАТЬ ДИСК", "ディスクを解析"),
    "disc_none" to listOf("No optical disc detected", "Nenhum leitor óptico detectado", "Nenhum leitor óptico detetado", "Ningún lector detectado", "Привод не обнаружен", "光学ドライブ未検出"),
    "rip_out" to listOf("Save Extracted ISO Path:", "Caminho para Salvar a ISO:", "Caminho para Guardar a ISO:", "Ruta de Destino ISO:", "Путь для сохранения ISO:", "ISO保存先パス:"),
    "rip_btn" to listOf("RIP / COPY DISC TO ISO", "EXTRAIR DISCO PARA ISO", "EXTRAIR DISCO PARA ISO", "RIPEAR DISCO A ISO", "РИПНУТЬ ДИСК В ISO", "ディスクをISOとして抽出"),
    "rip_done" to listOf("Disc extracted to ISO successfully!", "Disco extraído para ISO com sucesso!", "Disco extraído para ISO com sucesso!", "¡Disco extraído con éxito!", "Диск успешно скопирован в ISO!", "ディスクのISO抽出が完了しました！"),

    "clone_src" to listOf("Source Drive / Folder (Copy From):", "Unidade / Pasta de Origem (Copiar De):", "Unidade / Pasta de Origem (Copiar De):", "Origen (Copiar De):", "Исходная папка / диск:", "コピー元ドライブ / フォルダ:"),
    "clone_dst" to listOf("Destination Drive / Folder (Copy To):", "Unidade / Pasta de Destino (Copiar Para):", "Unidade / Pasta de Destino (Copiar Para):", "Destino (Copiar A):", "Целевая папка / диск:", "コピー先ドライブ / フォルダ:"),
    "clone_fmt_dst" to listOf("Clean destination folder prior to clone", "Limpar pasta/unidade de destino antes de clonar", "Limpar destino antes de clonar", "Limpiar destino antes de copiar", "Очистить целевую папку перед копированием", "コピー前にコピー先をクリーンアップ"),
    "clone_btn" to listOf("START DRIVE / OPL CLONE", "INICIAR CLONAGEM", "INICIAR CLONAGEM", "INICIAR CLONACIÓN", "НАЧАТЬ КЛОНИРОВАНИЕ", "ドライブ複製を開始"),
    "mig_drv" to listOf("Target OPL Drive / Folder:", "Unidade / Pasta OPL de Destino:", "Unidade / Pasta OPL de Destino:", "Unidad / Carpeta Destino:", "Целевой накопитель / папка:", "対象ドライブ / フォルダ:"),
    "mig_fs" to listOf("Target OPL Structure Mode:", "Modo de Estrutura OPL:", "Modo de Estrutura OPL:", "Modo de Estructura OPL:", "Режим структуры OPL:", "OPL構造モード:"),
    "mig_btn" to listOf("REBUILD & VERIFY OPL STORAGE", "RECONSTRUIR E ORGANIZAR ESTRUTURA OPL", "RECONSTRUIR ESTRUTURA OPL", "RECONSTRUIR ESTRUCTURA OPL", "ПЕРЕСОБРАТЬ СТРУКТУРУ OPL", "OPL構造を再構築"),
    "mig_conf" to listOf("This will verify and rebuild all OPL folders while preserving your game files. Continue?", "Isso irá verificar e reconstruir todas as pastas do OPL preservando seus jogos. Deseja continuar?", "Isto irá verificar e reconstruir as pastas do OPL. Continuar?", "¿Deseas reconstruir la estructura OPL?", "Пересобрать структуру папок OPL?", "OPLフォルダ構造を再構築します。続行しますか？"),

    "cht_folder" to listOf("CHT Folder:", "Pasta CHT:", "Pasta CHT:", "Carpeta CHT:", "Папка CHT:", "CHTフォルダ:"),
    "cht_disabled" to listOf("DISABLED", "DESATIVADO", "DESATIVADO", "DESACTIVADO", "ОТКЛЮЧЕНО", "無効"),
    "cht_enabled" to listOf("ENABLED", "ATIVO", "ATIVO", "ACTIVADO", "АКТИВНО", "有効"),
    "cht_add" to listOf("+ ADD CHEAT", "+ ADICIONAR CHEAT", "+ ADICIONAR CHEAT", "+ AÑADIR CHEAT", "+ ДОБАВИТЬ ЧИТ", "+ チート追加"),
    "cht_edit" to listOf("EDIT CHEAT", "EDITAR CHEAT", "EDITAR CHEAT", "EDITAR CHEAT", "РЕДАКТИРОВАТЬ", "チート編集"),
    "cht_enable" to listOf("ENABLE", "HABILITAR", "ATIVAR", "HABILITAR", "ВКЛЮЧИТЬ", "有効化"),
    "cht_disable" to listOf("DISABLE", "DESABILITAR", "DESATIVAR", "DESHABILITAR", "ОТКЛЮЧИТЬ", "無効化"),
    "cht_import" to listOf("Import .cht File", "Importar arquivo .cht", "Importar ficheiro .cht", "Importar archivo .cht", "Импортировать файл .cht", ".chtファイルをインポート"),
    "cht_create" to listOf("Create from Scratch", "Criar do Zero", "Criar de Raiz", "Crear desde Cero", "Создать с нуля", "新規作成"),
    "cht_name" to listOf("Cheat Filename (Game ID):", "Nome do Arquivo (ID do Jogo):", "Nome do Ficheiro (ID do Jogo):", "Nombre (ID de Juego):", "Имя файла (ID игры):", "ファイル名 (ゲームID):"),
    "cht_save" to listOf("SAVE CHEAT", "SALVAR CHEAT", "GUARDAR CHEAT", "GUARDAR CHEAT", "СОХРАНИТЬ ЧИТ", "チート保存"),
    "cht_none" to listOf("No cheat selected!", "Nenhum cheat selecionado!", "Nenhum cheat selecionado!", "¡Ningún cheat seleccionado!", "Чит не выбран!", "チートが選択されていません！"),
    "cht_err" to listOf("Error processing cheat:", "Erro ao processar cheat:", "Erro ao processar cheat:", "Error al procesar cheat:", "Ошибка обработки чита:", "チート処理エラー:"),
    "cht_succ" to listOf("Cheat saved successfully!", "Cheat salvo com sucesso!", "Cheat guardado com sucesso!", "¡Cheat guardado con éxito!", "Чит успешно сохранен!", "チートが正常に保存されました！"),
    "cht_sel_game" to listOf("Select Game from Library:", "Selecionar Jogo da Biblioteca:", "Selecionar Jogo da Biblioteca:", "Seleccionar Juego de la Biblioteca:", "Выбрать игру из библиотеки:", "ライブラリからゲームを選択:"),
    "cht_manual" to listOf("Custom / Manual", "Personalizado / Manual", "Personalizado / Manual", "Personalizado / Manual", "Пользовательский / Вручную", "カスタム / 手動"),

    "apa_title" to listOf("APA HDD EXPLORER", "EXPLORADOR DE HDD APA", "EXPLORADOR DE HDD APA", "EXPLORADOR HDD APA", "ПРОВОДНИК APA HDD", "APA HDDエクスプローラー"),
    "apa_drv" to listOf("PS2 APA Raw Image (.IMG / .BIN):", "Imagem de HD PS2 APA (.IMG / .BIN):", "Imagem de Disco PS2 APA (.IMG / .BIN):", "Imagen HDD APA (.IMG / .BIN):", "Образ диска APA (.IMG / .BIN):", "PS2 APAディスクイメージ (.IMG / .BIN):"),
    "apa_btn_open" to listOf("INSPECT .IMG", "ABRIR .IMG", "ABRIR .IMG", "ABRIR .IMG", "ОТКРЫТЬ .IMG", ".IMGを開く"),
    "apa_btn_scan_drv" to listOf("RESCAN IMAGE", "REANALISAR IMAGEM", "REANALISAR IMAGEM", "REANALIZAR", "ПЕРЕЧИТАТЬ", "再スキャン"),
    "apa_btn_raw" to listOf("BACKUP RAW .IMG", "CRIAR CÓPIA .IMG", "CRIAR CÓPIA .IMG", "COPIA A .IMG", "ДАМП В .IMG", "RAW .IMGバックアップ"),
    "apa_btn_ext" to listOf("EXTRACT HDL GAMES", "EXTRAIR JOGOS DO HD", "EXTRAIR JOGOS DO DISCO", "EXTRAER JUEGOS", "ИЗВЛЕЧЬ ИГРЫ", "HDLゲーム抽出"),

    "app_name" to listOf("Application Display Title:", "Nome do Aplicativo no OPL:", "Nome da Aplicação no OPL:", "Nombre de Aplicación:", "Имя приложения в OPL:", "OPL上の表示アプリ名:"),
    "app_elf" to listOf("Path to .ELF Binary:", "Arquivo Executável .ELF:", "Ficheiro Executável .ELF:", "Ejecutable .ELF:", "Путь к файлу .ELF:", ".ELFバイナリのパス:"),
    "app_drv" to listOf("Target OPL Drive / Folder:", "Pendrive / Pasta OPL de Destino:", "Pen USB / Pasta OPL de Destino:", "Unidad / Carpeta OPL Destino:", "Целевой диск / папка OPL:", "インストール先フォルダ:"),
    "app_btn" to listOf("INSTALL HOMEBREW TO OPL APPS", "INSTALAR APLICATIVO NO OPL", "INSTALAR APLICAÇÃO NO OPL", "INSTALAR EN MENÚ APPS", "УСТАНОВИТЬ В OPL APPS", "OPLのAPPSへインストール"),
    "app_succ" to listOf("Homebrew installed successfully!", "Aplicativo instalado com sucesso!", "Aplicação instalada com sucesso!", "¡Instalado con éxito!", "Приложение успешно установлено!", "正常にインストールされました！"),

    "set_sub" to listOf("Customize theme, language, audio channels, animation style, and Potato Mode performance.", "Personalize tema, idioma, canais de áudio, estilo de animação e desempenho do Modo Batata.", "Personalize tema, idioma, canais de áudio, estilo de animação e desempenho do Modo Batata.", "Personaliza tema, idioma, canales de audio, estilo de animación y Modo Patata.", "Настройте тему, язык, звуковые эффекты, стиль анимации и Режим Картошки.", "テーマ、言語、効果音・タブ切替音、アニメーション種類、ポテトモードを設定します。"),
    "set_app" to listOf("APPEARANCE & LANGUAGE", "APARÊNCIA, TEMA & IDIOMA", "APARÊNCIA, TEMA & IDIOMA", "APARIENCIA E IDIOMA", "ВНЕШНИЙ ВИД И ЯЗЫК", "外観・テーマ・言語"),
    "set_theme" to listOf("INTERFACE THEME", "TEMA VISUAL", "TEMA VISUAL", "TEMA DE LA INTERFAZ", "ТЕМА ИНТЕРФЕЙСА", "インターフェーステーマ"),
    "set_anim_style" to listOf("PAGE ANIMATION VARIATION", "VARIAÇÃO DA ANIMAÇÃO DE ABAS", "VARIAÇÃO DA ANIMAÇÃO DE ABAS", "ESTILO DE ANIMACIÓN", "ВАРИАНТ АНИМАЦИИ ВКЛАДОК", "画面切替アニメーションの種類"),
    "anim_slide" to listOf("Horizontal Slide", "Deslize Lateral (Slide)", "Deslize Lateral (Slide)", "Deslizamiento Lateral", "Горизонтальный слайд", "横スライド (Slide)"),
    "anim_rise" to listOf("Vertical Rise", "Subida Suave (Rise)", "Subida Suave (Rise)", "Elevación Suave", "Плавный подъем", "縦ライズ (Rise)"),
    "anim_zoom" to listOf("Center Pop / Zoom", "Expansão Central (Zoom)", "Expansão Central (Zoom)", "Zoom Central", "Масштабирование (Zoom)", "ズームポップ (Zoom)"),
    "anim_step" to listOf("Crisp Flash Step", "Transição Rápida (Step)", "Transição Rápida (Step)", "Paso Rápido", "Быстрый переход", "高速ステップ (Step)"),
    "set_beh" to listOf("AUDIO & PERFORMANCE", "ÁUDIO & DESEMPENHO", "ÁUDIO & DESEMPENHO", "AUDIO Y RENDIMIENTO", "ЗВУК И ПРОИЗВОДИТЕЛЬНОСТЬ", "サウンド＆パフォーマンス"),
    "set_snd" to listOf("Enable sound effects (clicks & alerts)", "Ativar efeitos sonoros (cliques e avisos)", "Ativar efeitos sonoros (cliques e avisos)", "Activar efectos de sonido", "Звуковые эффекты (клики и уведомления)", "操作音・通知サウンドを有効化"),
    "set_tab_snd" to listOf("Play sound when switching tabs", "Tocar som ao mudar de aba", "Tocar som ao mudar de separador", "Sonido al cambiar de pestaña", "Звук при переключении вкладок", "タブ切り替え時の効果音を鳴らす"),
    "set_bgm" to listOf("Background ambience music", "Música ambiente de fundo", "Música ambiente de fundo", "Música ambiental de fondo", "Фоновая музыка", "BGM（環境音楽）を再生"),
    "set_anim" to listOf("Smooth interface transitions", "Animações suaves na interface", "Animações suaves na interface", "Animaciones suaves", "Плавные анимации интерфейса", "スムーズな画面アニメーション"),
    "set_potato" to listOf("Potato Mode (Low-Spec / Max FPS)", "Modo Batata (PC Fraco / Desempenho Máximo)", "Modo Batata (PC Fraco / Desempenho Máximo)", "Modo Patata (Bajo Recursos / Máx FPS)", "Режим Картошки (Макс. скорость)", "ポテトモード（超軽量・高速）"),
    "set_potato_badge" to listOf("POTATO MODE ACTIVE", "MODO BATATA ATIVO", "MODO BATATA ATIVO", "MODO PATATA ACTIVO", "РЕЖИМ КАРТОШКИ", "ポテトモード有効"),
    "set_lang" to listOf("Language", "Idioma do Sistema", "Idioma do Sistema", "Idioma del Sistema", "Язык системы", "表示言語"),
    "set_rate" to listOf("Rate Project", "Avaliar o PS2Manager", "Avaliar o PS2Manager", "Calificar Proyecto", "Оценить проект", "プロジェクトを評価"),
    "dev_tools" to listOf("System & Diagnostics", "Sistema, Histórico & Diagnóstico", "Sistema, Histórico & Diagnóstico", "Sistema y Diagnóstico", "Система и диагностика", "システム＆診断ツール"),
    "dev_apa_sim" to listOf("Create Test APA HDD Image (.IMG)", "Gerar Imagem APA de Teste (.IMG)", "Gerar Imagem APA de Teste (.IMG)", "Crear Imagen APA de Prueba", "Создать тестовый образ APA (.IMG)", "テスト用APA HDDイメージ生成"),
    "set_log" to listOf("Export Diagnostic Log", "Exportar Relatório de Diagnóstico", "Exportar Relatório de Diagnóstico", "Exportar Reporte de Log", "Экспортировать отчет", "診断ログレポートを出力"),
    "ver_btn" to listOf("Version Rollback (/VER)", "Versões Anteriores (/VER)", "Versões Anteriores (/VER)", "Volver a Versión Previa", "Откат версии (/VER)", "以前のバージョンを起動"),
    "roadmap_btn" to listOf("Release History & Changelog", "Histórico de Versões", "Histórico de Versões", "Historial de Versiones", "История обновлений", "アップデート履歴"),

    "roadmap_title" to listOf("UPDATE ROADMAP & HISTORY", "LINHA DO TEMPO & HISTÓRICO", "HISTÓRICO & ROADMAP", "HISTORIAL Y CRONOGRAMA", "ИСТОРИЯ И ПЛАНЫ ОБНОВЛЕНИЙ", "アップデート履歴とロードマップ"),
    "roadmap_sub" to listOf("Drag the timeline to explore past and current releases.", "Arraste a linha do tempo para explorar todas as versões do PS2Manager.", "Arraste a linha do tempo para explorar todas as versões do PS2Manager.", "Arrastra la línea temporal para ver las versiones.", "Перемещайте ползунок для просмотра версий.", "スライダーを動かして各バージョンを確認できます。"),
    "roadmap_prev" to listOf("◀ Previous Version", "◀ Versão Anterior", "◀ Versão Anterior", "◀ Versión Anterior", "◀ Предыдущая версия", "◀ 前のバージョン"),
    "roadmap_next" to listOf("Next Version ▶", "Próxima Versão ▶", "Próxima Versão ▶", "Siguiente Versión ▶", "Следующая версия ▶", "次のバージョン ▶"),
    "roadmap_cur" to listOf("CURRENT VERSION", "VERSÃO ATUAL", "VERSÃO ATUAL", "VERSIÓN ACTUAL", "ТЕКУЩАЯ ВЕРСИЯ", "現在のバージョン"),

    "setup_welcome" to listOf("Welcome to PS2Manager 0.3 Beta", "Bem-vindo ao PS2Manager 0.3 Beta", "Bem-vindo ao PS2Manager 0.3 Beta", "Bienvenido a PS2Manager 0.3 Beta", "Добро пожаловать в PS2Manager 0.3 Beta", "PS2Manager 0.3 Betaへようこそ"),
    "setup_continue" to listOf("CONTINUE", "CONTINUAR", "CONTINUAR", "CONTINUAR", "ПРОДОЛЖИТЬ", "次へ進む"),
    "setup_lang" to listOf("Select your language:", "Selecione o seu idioma:", "Selecione o seu idioma:", "Selecciona tu idioma:", "Выберите ваш язык:", "言語を選択してください:"),
    "setup_model" to listOf("Select your PS2 model:", "Qual o modelo do seu PS2?", "Qual o modelo da sua PS2?", "¿Cuál es el modelo de tu PS2?", "Модель вашей PS2:", "PS2本体の型番:"),
    "setup_type" to listOf("Console Form Factor:", "Versão do Console:", "Versão da Consola:", "Tipo de Consola:", "Тип консоли:", "本体タイプ:"),
    "setup_finish" to listOf("Configuration ready! Let's get started.", "Tudo pronto! Vamos começar.", "Tudo pronto! Vamos começar.", "¡Todo listo! Comencemos.", "Все готово! Начинаем работу.", "準備完了！始めましょう。"),

    "msg_corruption_warn" to listOf(
        "Active disk operation in progress! Closing now may corrupt your game files.",
        "Há uma gravação em andamento! Fechar agora pode corromper seus arquivos.",
        "Há uma gravação em curso! Fechar agora pode corromper os seus ficheiros.",
        "¡Operación en curso! Cerrar ahora podría dañar tus archivos.",
        "Идет запись файлов! Закрытие программы может повредить данные.",
        "ディスク書き込み処理中です！今閉じるとファイルが破損する恐れがあります。"
    ),
    "msg_download_warn" to listOf(
        "A download is in progress, closing PS2Manager may corrupt this file.",
        "Um download está em progresso, fechando o PS2Manager pode corromper esse arquivo.",
        "Um download está em progresso, fechar o PS2Manager pode corromper esse ficheiro.",
        "Hay una descarga en progreso, cerrar PS2Manager puede corromper este archivo.",
        "Идет загрузка файла, закрытие PS2Manager может повредить этот файл.",
        "ダウンロードが進行中です。PS2Managerを閉じるとファイルが破損する可能性があります。"
    ),
    "modal_game_profile" to listOf("PS2Manager - Game Profile", "PS2Manager - Perfil do Jogo", "PS2Manager - Perfil do Jogo", "PS2Manager - Perfil del Juego", "PS2Manager - Профиль игры", "PS2Manager - ゲームプロファイル"),
    "modal_rollback" to listOf("PS2Manager - Version Rollback", "PS2Manager - Histórico de Versões", "PS2Manager - Histórico de Versões", "PS2Manager - Historial de Versiones", "PS2Manager - Откат версии", "PS2Manager - バージョン履歴"),
    "ver_empty" to listOf("No previous executables in /VER folder.", "Nenhum executável anterior na pasta /VER.", "Nenhum executável anterior na pasta /VER.", "No hay ejecutables anteriores en /VER.", "Нет предыдущих исполняемых файлов в /VER.", "/VERフォルダに以前の実行ファイルがありません。"),
    "ver_launch" to listOf("Launch", "Executar", "Executar", "Ejecutar", "Запустить", "実行"),
    "game_id" to listOf("Game ID", "ID do Jogo", "ID do Jogo", "ID del Juego", "ID игры", "ゲームID"),
    "game_format" to listOf("Format / Media", "Formato / Mídia", "Formato / Multimédia", "Formato / Medio", "Формат / Носитель", "フォーマット/メディア"),
    "game_size" to listOf("Size", "Tamanho", "Tamanho", "Tamaño", "Размер", "サイズ"),
    "game_region" to listOf("Region", "Região", "Região", "Región", "Регион", "リージョン"),
    "recovery_title" to listOf("Recovery", "Recuperação", "Recuperação", "Recuperación", "Восстановление", "復元"),
    "recovery_msg" to listOf("Interrupted file transfer detected from a previous session!\nDo you want to open the queue?", "Transferência interrompida anteriormente detectada!\nDeseja abrir a área de instalação?", "Transferência interrompida anteriormente detetada!\nDeseja abrir a área de instalação?", "¡Se detectó una transferencia interrumpida anterior!\n¿Desea revisar?", "Обнаружена прерванная передача файлов!\nОткрыть установщик?", "以前の中断されたファイル転送が検出されました！\nインストール画面を開きますか？"),
    "iso_files" to listOf("PS2 Game Images", "Jogos de PS2 (*.iso *.zso *.bin)", "Jogos de PS2 (*.iso *.zso *.bin)", "Juegos de PS2 (*.iso *.zso *.bin)", "Образы PS2 (*.iso *.zso *.bin)", "PS2イメージ (*.iso *.zso *.bin)"),
    "news_btn_update" to listOf("Update", "Fazer Update", "Fazer Update", "Actualizar", "Обновить", "アップデート"),
    "set_bg_title" to listOf("Background & Window Appearance", "Plano de Fundo & Transparência", "Plano de Fundo & Transparência", "Fondo y Transparencia", "Фон и прозрачность", "背景・透明度・ぼかし設定"),
    "set_bg_img" to listOf("Select Image...", "Escolher Imagem...", "Escolher Imagem...", "Elegir Imagen...", "Выбрать фото...", "背景画像を選択..."),
    "set_bg_col" to listOf("Solid Color...", "Cor Sólida...", "Cor Sólida...", "Color Sólido...", "Цвет фона...", "背景色を選択..."),
    "set_bg_reset" to listOf("Reset", "Padrão", "Padrão", "Restablecer", "Сброс", "リセット"),
    "set_bg_transp" to listOf("Window Opacity / Transparency", "Transparência da Janela", "Transparência da Janela", "Transparencia de Ventana", "Прозрачность окна", "ウィンドウの透明度"),
    "set_bg_blur" to listOf("Backdrop Blur", "Desfoque do Fundo (Blur)", "Desfoque do Fundo (Blur)", "Desenfoque del Fondo", "Размытие фона", "背景のぼかし"),

    "dl_sub" to listOf(
        "Browse and download PS2 ISO games directly from romsfun.com.",
        "Navegue e baixe jogos ISO de PS2 diretamente pelo romsfun.com.",
        "Navegue e descarregue jogos ISO de PS2 diretamente em romsfun.com.",
        "Explora y descarga juegos ISO de PS2 directamente desde romsfun.com.",
        "Скачивайте образы PS2 ISO напрямую с romsfun.com.",
        "romsfun.comからPS2のISOゲームを直接検索・ダウンロードします。"
    ),
    "dl_go" to listOf("Go", "Ir", "Ir", "Ir", "Перейти", "移動"),
    "dl_downloading" to listOf("Downloading:", "Baixando:", "A transferir:", "Descargando:", "Загрузка:", "ダウンロード中:"),
    "dl_finished" to listOf("Download finished!", "Download concluído!", "Transferência concluída!", "¡Descarga completada!", "Загрузка завершена!", "ダウンロード完了！"),
    "dl_smart_msg" to listOf(
        "Think you're clever, huh?",
        "Você se acha esperto né?",
        "Achas-te esperto, não é?",
        "¿Te crees muy listo, no?",
        "Думаешь, самый умный, да?",
        "賢いと思ってるんだろう？"
    ),

    "set_priv_hdr" to listOf("PRIVACY & TELEMETRY", "PRIVACIDADE & TELEMETRIA", "PRIVACIDADE & TELEMETRIA", "PRIVACIDAD Y TELEMETRÍA", "КОНФИДЕНЦИАЛЬНОСТЬ И ТЕЛЕМЕТРИЯ", "プライバシーと利用統計"),
    "set_priv_main" to listOf(
        "I don't want to send which features I'm using or what I'm doing.",
        "Não quero enviar quais funções estou usando ou o que estou fazendo.",
        "Não quero enviar quais funções estou a usar ou o que estou a fazer.",
        "No quiero enviar qué funciones estoy usando ni lo que estoy haciendo.",
        "Я не хочу отправлять данные о том, какие функции я использую.",
        "使用中の機能や操作内容を送信したくない。"
    ),
    "set_priv_sub" to listOf(
        "Send very little information (only accessed features and time in PS2Manager)",
        "Enviar bem poucas informações (somente funções acessadas e tempo no PS2Manager)",
        "Enviar muito poucas informações (apenas funções acedidas e tempo no PS2Manager)",
        "Enviar muy poca información (solo funciones usadas y tiempo en PS2Manager)",
        "Отправлять минимум данных (только открытые функции и время в PS2Manager)",
        "最小限の情報のみ送信（開いた機能と使用時間のみ）"
    ),
    "priv_modal_title" to listOf("Are you sure?", "Tem certeza?", "Tem a certeza?", "¿Estás seguro?", "Вы уверены?", "本当によろしいですか？"),
    "priv_modal_body" to listOf(
        "Are you sure? Keeping this enabled does not expose your location or IP; the only things it shows are which features you used and how long PS2Manager stayed open on your phone, along with some other information. If you don't want it to send literally everything about what you do in PS2Manager, here is a sub-option to send very little information: with this option enabled, only the features you enter and the time you spend in PS2Manager remain available.",
        "Tem certeza? Deixar isso habilitado não expõe sua localização ou IP, as únicas coisas que mostra é quais funções você usou e quanto tempo o PS2Manager ficou aberto dentro do seu celular, além de algumas outras informações. Se você não quer que envie literalmente tudo sobre o que você faz no PS2Manager, aqui está uma sub-opção de enviar bem poucas informações: com essa opção habilitada, somente as funções que você entra e o tempo que você passa no PS2Manager ficam disponíveis.",
        "Tem a certeza? Deixar isto ativado não expõe a sua localização ou IP, as únicas coisas que mostra é quais funções usou e quanto tempo o PS2Manager ficou aberto no seu telemóvel, além de algumas outras informações. Se não quer que envie literalmente tudo sobre o que faz no PS2Manager, aqui está uma sub-opção de enviar muito poucas informações: com esta opção ativada, somente as funções em que entra e o tempo que passa no PS2Manager ficam disponíveis.",
        "¿Estás seguro? Dejar esto habilitado no expone tu ubicación ni tu IP; lo único que muestra es qué funciones usaste y cuánto tiempo estuvo abierto PS2Manager dentro de tu celular, además de otras informaciones. Si no quieres que envíe literalmente todo sobre lo que haces en PS2Manager, aquí tienes una sub-opción para enviar muy poca información: con esta opción habilitada, solo quedan disponibles las funciones a las que entras y el tiempo que pasas en PS2Manager.",
        "Вы уверены? Включение этой функции не раскрывает ваше местоположение или IP — отображаются только используемые функции, время работы PS2Manager на вашем телефоне и базовая информация. Если вы не хотите отправлять всё, ниже есть под-опция для отправки минимума данных: будут доступны только открытые функции и время в PS2Manager.",
        "本当によろしいですか？これを有効にしたままでも位置情報やIPアドレスは公開されません。表示されるのは、使用した機能とスマホでPS2Managerを開いていた時間、その他の基本情報のみです。すべての操作情報を送りたくない場合は、下のサブオプションを有効にすると、開いた機能とPS2Managerの使用時間のみが送信されます。"
    ),
    "priv_btn_keep" to listOf("Nah, never mind", "Nah, deixa pra la", "Nah, deixa para lá", "Nah, déjalo así", "Да ладно, оставить", "いや、このままでいい"),
    "priv_btn_disable_all" to listOf(
        "I want to disable this without enabling sub-options",
        "Quero desativar isso sem ligar sub-escolhas",
        "Quero desativar isto sem ligar sub-escolhas",
        "Quiero desactivar esto sin activar sub-opciones",
        "Отключить это без включения под-опций",
        "サブオプションを有効にせず無効化する"
    ),

    // Controle Remoto, Patch Obrigatório, Manutenção de Abas, Feedback & Crash Reporter (0.2 Beta)
    "blk_title" to listOf("Access Blocked", "Acesso Bloqueado", "Acesso Bloqueado", "Acceso Bloqueado", "Доступ заблокирован", "アクセスがブロックされました"),
    "blk_default_msg" to listOf(
        "PS2Manager access has been temporarily blocked by the developer.",
        "O acesso ao PS2Manager foi bloqueado pelo desenvolvedor.",
        "O acesso ao PS2Manager foi bloqueado pelo programador.",
        "El acceso a PS2Manager ha sido bloqueado por el desarrollador.",
        "Доступ к PS2Manager был заблокирован разработчиком.",
        "PS2Managerへのアクセスは開発者によってブロックされました。"
    ),
    "blk_btn_close" to listOf("Close App", "Fechar App", "Fechar App", "Cerrar App", "Закрыть приложение", "アプリを閉じる"),

    "patch_avail_title" to listOf(
        "Patch available!",
        "Patch disponível!",
        "Patch disponível!",
        "¡Parche disponible!",
        "Доступен патч!",
        "パッチが利用可能です！"
    ),
    "patch_ask_sub" to listOf(
        "Do you want to update?",
        "Você quer atualizar?",
        "Deseja atualizar?",
        "¿Quieres actualizar?",
        "Хотите обновиться?",
        "アップデートしますか？"
    ),
    "patch_btn_yes" to listOf(
        "Yes, I want to update",
        "Sim, eu quero atualizar",
        "Sim, eu quero atualizar",
        "Sí, quiero actualizar",
        "Да, я хочу обновиться",
        "はい、アップデートします"
    ),
    "patch_btn_no_crit" to listOf(
        "No, even with critical fixes I don't want to update",
        "Não, mesmo tendo erros críticos eu não quero atualizar",
        "Não, mesmo tendo erros críticos eu não quero atualizar",
        "No, aunque haya errores críticos no quiero actualizar",
        "Нет, даже при критических ошибках я не хочу обновляться",
        "いいえ、重大な修正があってもアップデートしません"
    ),
    "patch_confirm_body" to listOf(
        "Are you sure? This patch may have fixed critical bugs, and you won't need to open any external link! It updates right here without changing your version!",
        "Você tem certeza? Esse patch pode ter corrigido erros críticos, além que você não vai precisar entrar em link nenhum! Ele vai atualizar aqui mesmo, sem mudar você de versão!",
        "Tem a certeza? Este patch pode ter corrigido erros críticos, além de não precisar de abrir nenhum link! Ele atualiza aqui mesmo sem mudar de versão!",
        "¿Estás seguro? Este parche puede haber corregido errores críticos y no tendrás que abrir ningún enlace. ¡Se actualiza aquí mismo sin cambiarte de versión!",
        "Вы уверены? Этот патч может исправлять критические ошибки, и вам не нужно переходить по ссылкам — обновление произойдет прямо здесь без смены версии!",
        "本当によろしいですか？このパッチには重大なエラーの修正が含まれている可能性があり、外部リンクを開く必要なく、バージョンを変えずにここで直接更新されます！"
    ),
    "patch_btn_still_no" to listOf(
        "Either way, I don't want to",
        "Do mesmo jeito, eu não quero",
        "Do mesmo jeito, eu não quero",
        "De todos modos, no quiero",
        "Всё равно не хочу",
        "それでもアップデートしない"
    ),
    "patch_boot_updating" to listOf(
        "Updating...",
        "Atualizando...",
        "A atualizar...",
        "Actualizando...",
        "Обновление...",
        "アップデート中..."
    ),
    "patch_boot_checking" to listOf(
        "Checking latest fixes...",
        "Verificando atualizações...",
        "A verificar atualizações...",
        "Buscando correcciones...",
        "Проверка исправлений...",
        "最新の修正を確認中..."
    ),
    "patch_mandatory_hint" to listOf(
        "Updating directly inside PS2Manager...",
        "Atualizando diretamente no PS2Manager...",
        "A atualizar diretamente no PS2Manager...",
        "Actualizando directamente en PS2Manager...",
        "Обновление прямо внутри PS2Manager...",
        "PS2Manager内で直接アップデート中..."
    ),
    "patch_btn_download" to listOf("Download", "Download", "Transferir", "Descargar", "Скачать", "ダウンロード"),
    "patch_downloading" to listOf("Downloading patch...", "Baixando patch...", "A transferir patch...", "Descargando parche...", "Загрузка патча...", "パッチをダウンロード中..."),
    "patch_applying" to listOf("Applying patch...", "Aplicando patch...", "A aplicar patch...", "Aplicando parche...", "Применение патча...", "パッチを適用中..."),
    "patch_restarting" to listOf("Patch installed! Restarting...", "Patch instalado! Reiniciando...", "Patch instalado! A reiniciar...", "¡Parche instalado! Reiniciando...", "Патч установлен! Перезапуск...", "パッチ適用完了！再起動中..."),

    "tab_maint_msg" to listOf(
        "Under maintenance, will be fixed soon",
        "Em manutenção, será corrigido em breve",
        "Em manutenção, será corrigido em breve",
        "En mantenimiento, se corregirá pronto",
        "На техническом обслуживании, скоро будет исправлено",
        "メンテナンス中です。まもなく修正されます"
    ),

    "fb_btn" to listOf("Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar Comentarios", "Отправить отзыв", "フィードバックを送信"),
    "fb_title" to listOf("Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar Comentarios", "Отправить отзыв", "フィードバックを送信"),
    "fb_sub" to listOf(
        "Write a message, bug report, or suggestion directly to the PS2Manager developer:",
        "Escreva uma mensagem, relato de bug ou sugestão direto para o desenvolvedor:",
        "Escreva uma mensagem, relato de erro ou sugestão diretamente para o programador:",
        "Escribe un mensaje, reporte de error o sugerencia directamente al desarrollador:",
        "Напишите сообщение, отчёт об ошибке или предложение напрямую разработчику:",
        "開発者へ直接メッセージ・バグ報告・要望を送信できます："
    ),
    "fb_send_btn" to listOf("Send Feedback", "Enviar Feedback", "Enviar Feedback", "Enviar", "Отправить", "送信"),
    "fb_sending" to listOf("Sending...", "Enviando...", "A enviar...", "Enviando...", "Отправка...", "送信中..."),
    "fb_sent_ok" to listOf("Feedback sent! Thank you.", "Feedback enviado com sucesso!", "Feedback enviado com sucesso!", "¡Feedback enviado con éxito!", "Отзыв отправлен!", "フィードバックを送信しました！"),
    "fb_send_err" to listOf("Failed to send feedback", "Erro ao enviar feedback", "Erro ao enviar feedback", "Error al enviar feedback", "Ошибка отправки отзыва", "送信に失敗しました"),
    "fb_empty_err" to listOf("Please type a message first.", "Digite uma mensagem antes de enviar.", "Escreva uma mensagem antes de enviar.", "Escribe un mensaje primero.", "Сначала введите сообщение.", "メッセージを入力してください。"),

    "crash_prompt_title" to listOf("Critical Error", "Erro Crítico", "Erro Crítico", "Error Crítico", "Критическая ошибка", "重大なエラー"),
    "crash_prompt_q" to listOf(
        "Do you want to send this error to be fixed?",
        "Deseja enviar esse erro para conserto?",
        "Deseja enviar esse erro para conserto?",
        "¿Deseas enviar este error para su corrección?",
        "Отправить отчет об этой ошибке для исправления?",
        "このエラーを修正のために送信しますか？"
    ),
    "crash_prompt_sub" to listOf(
        "A detailed technical log will be sent to the developer with the exact location of the error.",
        "Um log técnico detalhado será enviado ao desenvolvedor marcando exatamente onde o erro aconteceu.",
        "Será enviado um registo técnico detalhado ao programador indicando exatamente onde o erro ocorreu.",
        "Se enviará un registro técnico detallado al desarrollador indicando exactamente dónde ocurrió el error.",
        "Разработчику будет отправлен подробный журнал с точным местом ошибки.",
        "エラー発生箇所を明示した詳細ログが開発者へ送信されます。"
    ),
    "btn_yes" to listOf("Yes", "Sim", "Sim", "Sí", "Да", "はい"),
    "btn_no" to listOf("No", "Não", "Não", "No", "Нет", "いいえ"),
    "crash_sending" to listOf("Sending detailed log...", "Enviando log detalhado...", "A enviar log detalhado...", "Enviando registro...", "Отправка журнала...", "詳細ログを送信中..."),
    "crash_sent_ok" to listOf("Error report sent! Thank you.", "Relatório de erro enviado para conserto!", "Relatório de erro enviado!", "¡Reporte enviado para corrección!", "Отчет об ошибке отправлен!", "エラーレポートを送信しました！"),
    "crash_sent_err" to listOf("Could not send error report.", "Não foi possível enviar o relatório de erro.", "Não foi possível enviar o relatório.", "No se pudo enviar el reporte.", "Не удалось отправить отчет.", "エラーレポートを送信できませんでした。"),

    "norm_err_title" to listOf(
        "The program responded with this:",
        "O programa respondeu com isso:",
        "O programa respondeu com isto:",
        "El programa respondió con esto:",
        "Программа ответила следующим:",
        "プログラムの応答:"
    ),
    "btn_close" to listOf("Close", "Fechar", "Fechar", "Cerrar", "Закрыть", "閉じる"),

    "fb_my_title" to listOf(
        "My Feedbacks & Dev Replies",
        "Meus Feedbacks & Respostas",
        "Os Meus Feedbacks & Respostas",
        "Mis Comentarios y Respuestas",
        "Мои отзывы и ответы",
        "送信済みフィードバックと返信"
    ),
    "fb_my_empty" to listOf(
        "You haven't sent any feedback yet.",
        "Você ainda não enviou nenhum feedback.",
        "Ainda não enviou nenhum feedback.",
        "Todavía no has enviado ningún comentario.",
        "Вы еще не отправляли отзывов.",
        "まだフィードバックを送信していません。"
    ),
    "fb_my_loading" to listOf(
        "Checking replies...",
        "Verificando respostas...",
        "A verificar respostas...",
        "Comprobando respuestas...",
        "Проверка ответов...",
        "返信を確認中..."
    ),
    "fb_status_wait" to listOf(
        "Awaiting reply",
        "Sem resposta ainda",
        "Sem resposta ainda",
        "Esperando respuesta",
        "Ожидает ответа",
        "返信待ち"
    ),
    "fb_status_replied" to listOf(
        "Replied by Dev",
        "Respondido pelo Dev",
        "Respondido pelo Dev",
        "Respondido por el Dev",
        "Есть ответ разработчика",
        "開発者から返信あり"
    ),
    "fb_dev_reply" to listOf(
        "Developer Reply:",
        "Resposta do Desenvolvedor:",
        "Resposta do Programador:",
        "Respuesta del Desarrollador:",
        "Ответ разработчика:",
        "開発者からの返信:"
    ),
    "fb_refresh" to listOf("Refresh", "Atualizar", "Atualizar", "Actualizar", "Обновить", "更新"),
    "patch_boot_installing" to listOf(
        "Installing required patch...",
        "Instalando patch mais recente...",
        "A instalar patch mais recente...",
        "Instalando el parche más reciente...",
        "Установка последнего патча...",
        "最新パッチをインストール中..."
    ),
    "patch_st_title" to listOf(
        "PATCH STATUS",
        "STATUS DE PATCHES",
        "ESTADO DE PATCHES",
        "ESTADO DE PARCHES",
        "СТАТУС ПАТЧЕЙ",
        "パッチ状況"
    ),
    "patch_st_current" to listOf(
        "Current Patch:",
        "Patch Atual:",
        "Patch Atual:",
        "Parche Actual:",
        "Текущий патч:",
        "現在のパッチ:"
    ),
    "patch_st_downloaded" to listOf(
        "Downloaded Patches:",
        "Patches Baixados:",
        "Patches Transferidos:",
        "Parches Descargados:",
        "Скачанные патчи:",
        "ダウンロード済み:"
    ),
    "patch_st_pending" to listOf(
        "Pending Patch:",
        "Patch Pendente:",
        "Patch Pendente:",
        "Parche Pendiente:",
        "Ожидающий патч:",
        "保留中のパッチ:"
    ),
    "patch_st_base" to listOf(
        "Base (Original)",
        "Original (Sem Patch)",
        "Original (Sem Patch)",
        "Original (Sin Parche)",
        "Базовая версия",
        "オリジナル (未適用)"
    ),
    "patch_st_none" to listOf(
        "None",
        "Nenhum",
        "Nenhum",
        "Ninguno",
        "Нет",
        "なし"
    ),
    "patch_st_uptodate" to listOf(
        "Up to date",
        "Em dia (Atualizado)",
        "Em dia (Atualizado)",
        "Al día (Actualizado)",
        "Актуально",
        "最新です"
    ),
    "patch_st_install_now" to listOf(
        "Install Pending Patch",
        "Instalar Patch Pendente",
        "Instalar Patch Pendente",
        "Instalar Parche Pendiente",
        "Установить патч",
        "保留パッチを適用"
    ),
    "patch_btn_later" to listOf(
        "Close for now",
        "Fechar por agora",
        "Fechar por agora",
        "Cerrar por ahora",
        "Закрыть пока",
        "後で閉じる"
    ),
    "arch_title" to listOf(
        "Direct Archive Installer (.ZIP / .7Z / .RAR)",
        "Extrair e Instalar (.ZIP / .7Z / .RAR)",
        "Extrair e Instalar (.ZIP / .7Z / .RAR)",
        "Extraer e Instalar (.ZIP / .7Z / .RAR)",
        "Установка из архива (.ZIP / .7Z / .RAR)",
        "圧縮ゲーム直接インストール"
    ),
    "arch_sub" to listOf(
        "Extracts compressed games, checks device and destination free space before and after extraction, and sends directly to USB or storage.",
        "Descompacta jogos com o extrator integrado, verifica espaço livre antes e depois e envia direto pro pendrive ou HD.",
        "Descompacta jogos com extrator integrado, verifica espaço livre antes e depois e envia direto para o destino.",
        "Descomprime juegos, verifica espacio antes y después y los envía directo al USB o almacenamiento.",
        "Быстрая распаковка игр с двойной проверкой свободного места до и после распаковки.",
        "圧縮ゲームを展開し、前後の空き容量を確認して直接転送します。"
    ),
    "arch_src_lbl" to listOf("Compressed Game Archive:", "Arquivo Compactado do Jogo:", "Ficheiro Compactado:", "Archivo Comprimido:", "Архив с игрой:", "圧縮ゲームファイル:"),
    "arch_dst_lbl" to listOf("Destination Drive / Folder:", "Destino (Pendrive / Pasta OPL):", "Destino (Pen / Pasta OPL):", "Destino (USB / Carpeta OPL):", "Папка / USB назначения:", "転送先ドライブ / フォルダ:"),
    "arch_name_lbl" to listOf("Custom Game Name (optional):", "Nome do Jogo (opcional):", "Nome do Jogo (opcional):", "Nombre del Juego (opcional):", "Название игры (опционально):", "ゲーム名（任意）:"),
    "arch_auto_split" to listOf("Auto-split > 4 GB on FAT32 (USBUtil)", "Dividir automaticamente > 4 GB (USBUtil)", "Dividir automaticamente > 4 GB (USBUtil)", "Dividir > 4 GB en FAT32 (USBUtil)", "Авто-разделение > 4 ГБ (USBUtil)", "4GB超を自動分割 (USBUtil)"),
    "arch_auto_art" to listOf("Download OPL cover art", "Baixar capa OPL após instalar", "Descarregar capa OPL", "Descargar carátula OPL", "Скачать обложку OPL", "OPLカバーを取得"),
    "arch_btn_inspect" to listOf("Check Space", "Verificar Espaço", "Verificar Espaço", "Verificar Espacio", "Проверить место", "容量確認"),
    "arch_btn_start" to listOf("EXTRACT & INSTALL", "DESCOMPACTAR E INSTALAR", "DESCOMPACTAR E INSTALAR", "DESCOMPRIMIR E INSTALAR", "РАСПАКОВАТЬ И УСТАНОВИТЬ", "展開してインストール"),
    "arch_btn_cancel" to listOf("Cancel", "Cancelar", "Cancelar", "Cancelar", "Отмена", "キャンセル"),
    "arch_ready" to listOf("Select an archive and destination.", "Selecione um arquivo compactado e o destino.", "Selecione um ficheiro e o destino.", "Selecciona un archivo y destino.", "Выберите архив и папку назначения.", "アーカイブと保存先を選択してください。"),
    "arch_done" to listOf("Archive extracted and installed!", "Jogo descompactado e instalado com sucesso!", "Jogo descompactado e instalado!", "¡Juego descomprimido e instalado!", "Игра успешно распакована и установлена!", "展開とインストールが完了しました！"),

    // 0.3 Beta: Christmas Mode, Beta Options, Debug Console, Batch ISO <-> ZSO & Complete Setup
    "set_xmas_mode" to listOf(
        "Christmas Mode (Festive Theme + Falling Snowflakes)",
        "Modo Natal (Tema Natalino + Flocos de Neve Caindo)",
        "Modo Natal (Tema Natalício + Flocos de Neve)",
        "Modo Navidad (Tema Navideño + Copos de Nieve)",
        "Рождественский режим (Тема + Падающий снег)",
        "クリスマスモード（ホリデーテーマ＋雪アニメーション）"
    ),
    "beta_btn" to listOf("Beta Options (Experimental)", "Opções em Desenvolvimento (Beta)", "Opções Beta (Experimental)", "Opciones Beta (Experimental)", "Бета-функции (Экспериментально)", "ベータ機能 (開発中)"),
    "beta_title" to listOf("Development Options (Beta)", "Opções em Desenvolvimento (Beta)", "Opções em Desenvolvimento (Beta)", "Opciones en Desarrollo (Beta)", "Опции разработки (Бета)", "開発中オプション (ベータ)"),
    "beta_sub" to listOf("Experimental features disabled by default. Toggle and apply to preview.", "Recursos experimentais desativados por padrão. Ative e aplique para testar.", "Recursos experimentais desativados por padrão.", "Funciones experimentales desactivadas por defecto.", "Экспериментальные функции, отключенные по умолчанию.", "デフォルト無効の実験的機能です。"),
    "beta_studio_t" to listOf("New PS2 Hardware Studio UI (Beta)", "Nova Interface PS2 Hardware Studio (Beta)", "Nova Interface PS2 Hardware Studio (Beta)", "Nueva Interfaz PS2 Hardware Studio (Beta)", "Новый интерфейс PS2 Hardware Studio (Бета)", "新UI: PS2 Hardware Studio (ベータ)"),
    "beta_studio_d" to listOf("Rebuilt hardware workstation shell with top status bar and refined accent indicators.", "Interface redesenhada com barra superior de hardware e indicadores refinados.", "Interface redesenhada com barra superior de hardware.", "Interfaz rediseñada con barra superior de hardware.", "Переработанный интерфейс со строкой состояния оборудования.", "上部ハードウェアバー付きの洗練された新インターフェース。"),
    "beta_compact_t" to listOf("Compact Density Layout", "Densidade Compacta da Interface", "Densidade Compacta", "Densidad Compacta", "Компактный режим", "コンパクト表示密度"),
    "beta_compact_d" to listOf("Tighter sidebar spacing and compact controls to fit more tools on screen.", "Espaçamento mais compacto na barra lateral e cartões para exibir mais itens.", "Espaçamento mais compacto na barra lateral.", "Espaciado más compacto en la barra lateral.", "Уменьшенные отступы для отображения большего числа элементов.", "余白を詰めて画面により多くの項目を表示します。"),
    "beta_patch_panel_t" to listOf("Show Patch Status Panel in Settings", "Mostrar Painel de Status de Patches nas Configurações", "Mostrar Painel de Patches nas Definições", "Mostrar Panel de Parches en Ajustes", "Показывать панель патчей в настройках", "設定画面にパッチ状況パネルを表示"),
    "beta_patch_panel_d" to listOf("Displays current patch level, downloaded patches, and 1-click pending patch install.", "Exibe o patch atual, histórico de patches baixados e botão de instalação rápida.", "Mostra o patch atual e instalação rápida.", "Muestra el parche actual e instalación rápida.", "Показывает текущий патч и быструю установку.", "現在のパッチと待機パッチの1クリック導入を表示。"),
    "beta_reset_btn" to listOf("Reset Beta Defaults", "Restaurar Padrões Beta", "Restaurar Padrões Beta", "Restablecer Beta", "Сбросить Бета", "ベータ設定を初期化"),
    "beta_apply_btn" to listOf("Apply & Close", "Aplicar e Fechar", "Aplicar e Fechar", "Aplicar y Cerrar", "Применить и закрыть", "適用して閉じる"),

    "debug_btn" to listOf("Debug", "Debug", "Debug", "Debug", "Debug", "Debug"),
    "debug_title" to listOf("PS2Manager — Debug & Diagnostics", "PS2Manager — Debug & Diagnóstico", "PS2Manager — Debug & Diagnóstico", "PS2Manager — Debug y Diagnóstico", "PS2Manager — Отладка и Диагностика", "PS2Manager — デバッグ＆診断"),
    "dbg_tab_user" to listOf("Userdata & Reset", "Userdata & Reset", "Userdata & Reset", "Datos y Reset", "Данные и Сброс", "データ初期化"),
    "dbg_tab_sys" to listOf("System & Storage", "Sistema & USB", "Sistema & USB", "Sistema y USB", "Система и USB", "システム診断"),
    "dbg_tab_patch" to listOf("Patches & Files", "Patches & Arquivos", "Patches & Ficheiros", "Parches y Archivos", "Патчи и Файлы", "パッチ・ファイル"),
    "dbg_tab_logs" to listOf("Logs & JSON", "Logs & JSON", "Logs & JSON", "Logs y JSON", "Логи и JSON", "ログ・JSON"),
    "dbg_reset_setup" to listOf("Reopen First-Run Setup Wizard", "Reabrir Setup Inicial", "Reabrir Setup Inicial", "Reabrir Asistente Inicial", "Открыть мастер настройки", "初回セットアップを再表示"),
    "dbg_clear_lib" to listOf("Clear Game Library List", "Limpar Lista da Biblioteca", "Limpar Lista da Biblioteca", "Limpiar Biblioteca", "Очистить библиотеку", "ゲームライブラリをクリア"),
    "dbg_clear_cache" to listOf("Clear Caches & Transfer Lock", "Limpar Caches & Trava de Transferência", "Limpar Caches & Trava", "Limpiar Caché y Bloqueos", "Очистить кэш и блокировки", "キャッシュとロックを消去"),
    "dbg_clear_lp" to listOf("Delete live_patch Folder", "Excluir Pasta live_patch", "Eliminar Pasta live_patch", "Eliminar Carpeta live_patch", "Удалить папку live_patch", "live_patch フォルダ削除"),
    "dbg_del_data" to listOf("Delete data.json (Reset Config)", "Excluir data.json (Resetar Config)", "Eliminar data.json", "Eliminar data.json", "Удалить data.json", "data.json を削除"),
    "dbg_wipe_all" to listOf("Wipe ALL Userdata (Factory Reset)", "Apagar TODO Userdata (Reset Total)", "Apagar TODO Userdata", "Borrar TODOS los Datos", "Сбросить все данные", "全ユーザーデータを初期化"),
    "dbg_rescan_usb" to listOf("Force USB OTG Rescan", "Forçar Re-scan USB OTG", "Re-scan USB OTG", "Reescanear USB OTG", "Сканировать USB OTG", "USB OTG 再スキャン"),
    "dbg_test_snd" to listOf("Test PS2 Audio", "Testar Áudio PS2", "Testar Áudio PS2", "Probar Audio PS2", "Тест звука PS2", "音声テスト"),
    "dbg_copy_log" to listOf("Copy", "Copiar", "Copiar", "Copiar", "Копировать", "コピー"),
    "dbg_export_log" to listOf("Export .log", "Exportar .log", "Exportar .log", "Exportar .log", "Экспорт .log", ".log出力"),

    "iso_mode_batch_zso" to listOf("Batch ISO ⇄ ZSO", "Lote ISO ⇄ ZSO", "Lote ISO ⇄ ZSO", "Lote ISO ⇄ ZSO", "Пакетный ISO ⇄ ZSO", "一括 ISO ⇄ ZSO"),
    "iso_batch_add" to listOf("+ Add Files", "+ Adicionar Arquivos", "+ Adicionar Ficheiros", "+ Añadir Archivos", "+ Добавить файлы", "+ ファイル追加"),
    "iso_batch_folder" to listOf("+ Add Folder", "+ Adicionar Pasta", "+ Adicionar Pasta", "+ Añadir Carpeta", "+ Добавить папку", "+ フォルダ追加"),
    "iso_batch_start" to listOf("CONVERT ALL IN QUEUE", "CONVERTER TODA A FILA", "CONVERTER TODA A FILA", "CONVERTIR TODA LA COLA", "КОНВЕРТИРОВАТЬ ОЧЕРЕДЬ", "キューを一括変換"),
    "iso_batch_out_lbl" to listOf("Output Folder (blank = same folder):", "Pasta de Saída (vazio = mesma pasta):", "Pasta de Saída (vazio = mesma pasta):", "Carpeta de Salida (vacío = misma):", "Папка вывода (пусто = исходная):", "出力フォルダ（空欄＝同じフォルダ）:"),
    "iso_batch_empty" to listOf("Queue is empty. Add ISO or ZSO files/folders to estimate space and batch convert.", "Fila vazia. Adicione arquivos ISO/ZSO ou pastas para estimar espaço e converter em lote.", "Fila vazia. Adicione ficheiros ISO/ZSO ou pastas.", "Cola vacía. Añade archivos ISO/ZSO o carpetas.", "Очередь пуста. Добавьте ISO или ZSO файлы.", "キューは空です。ISO/ZSOファイルやフォルダを追加してください。"),
    "iso_batch_done" to listOf("Batch conversion completed!", "Conversão em lote concluída!", "Conversão em lote concluída!", "¡Conversión por lotes completada!", "Пакетная конвертация завершена!", "一括変換が完了しました！"),

    "btn_back_short" to listOf("< Back", "< Voltar", "< Voltar", "< Atrás", "< Назад", "< 戻る"),
    "setup_step_1" to listOf("1. Language", "1. Idioma", "1. Idioma", "1. Idioma", "1. Язык", "1. 言語"),
    "setup_step_2" to listOf("2. PS2 Console", "2. Console PS2", "2. Consola PS2", "2. Consola PS2", "2. Консоль PS2", "2. PS2本体"),
    "setup_step_3" to listOf("3. Appearance", "3. Aparência", "3. Aparência", "3. Apariencia", "3. Внешний вид", "3. 外観"),
    "setup_step_4" to listOf("4. Finish", "4. Concluir", "4. Concluir", "4. Finalizar", "4. Готово", "4. 完了"),
    "setup_play_method" to listOf("Primary Play Method:", "Como você joga no PS2?", "Como joga na PS2?", "Método Principal:", "Способ запуска:", "主なプレイ方法:"),
    "setup_appearance_title" to listOf("Appearance, Christmas Mode & Audio", "Aparência, Modo Natal & Áudio", "Aparência, Modo Natal & Áudio", "Apariencia, Modo Navidad y Audio", "Внешний вид, Рождество и Звук", "外観・クリスマスモード・音声"),
    "setup_enable_studio" to listOf("Enable New PS2 Hardware Studio UI (Beta)", "Ativar Nova Interface PS2 Hardware Studio (Beta)", "Ativar Nova Interface Studio (Beta)", "Activar Interfaz PS2 Hardware Studio (Beta)", "Включить интерфейс PS2 Hardware Studio (Бета)", "新UI「PS2 Hardware Studio (ベータ)」を有効化"),
    "setup_launch_btn" to listOf("Launch PS2Manager", "Iniciar PS2Manager", "Iniciar PS2Manager", "Iniciar PS2Manager", "Запустить PS2Manager", "PS2Manager を起動"),
    "setup_sum_lang" to listOf("Language", "Idioma", "Idioma", "Idioma", "Язык", "言語"),
    "setup_sum_console" to listOf("PS2 Console", "Console PS2", "Consola PS2", "Consola PS2", "Консоль PS2", "PS2本体"),
    "setup_sum_theme" to listOf("Theme / Christmas", "Tema / Modo Natal", "Tema / Modo Natal", "Tema / Navidad", "Тема / Рождество", "テーマ / クリスマス"),
    "setup_sum_ui" to listOf("Interface", "Interface", "Interface", "Interfaz", "Интерфейс", "インターフェース"),
    "setup_ui_std" to listOf("Standard Classic", "Padrão Clássico", "Padrão Clássico", "Estándar Clásico", "Стандартный", "標準UI"),
    "word_on" to listOf("ON", "ATIVADO", "ATIVADO", "ACTIVADO", "ВКЛ", "ON"),
    "word_off" to listOf("OFF", "DESATIVADO", "DESATIVADO", "DESACTIVADO", "ВЫКЛ", "OFF"),
    "arch_space_lbl" to listOf("Estimated", "Estimado", "Estimado", "Estimado", "Оценка", "推定"),
    "arch_temp_lbl" to listOf("Temp free", "Temp livre", "Temp livre", "Temp libre", "Врем. своб.", "一時空き"),
    "arch_dest_lbl" to listOf("Dest free", "Destino livre", "Destino livre", "Destino libre", "Своб. место", "転送先空き")
)

class UserOperationalException(message: String) : Exception(message)

fun isNormalOperationalError(errorText: String, throwable: Throwable? = null, source: String = ""): Boolean {
    if (throwable != null) {
        if (throwable is UserOperationalException
            || throwable is java.io.FileNotFoundException
            || throwable is java.io.IOException
            || throwable is IllegalArgumentException
            || throwable is SecurityException
        ) return true
        if (throwable is NullPointerException
            || throwable is ClassCastException
            || throwable is IndexOutOfBoundsException
            || throwable is IllegalStateException
            || throwable is ArithmeticException
            || throwable is OutOfMemoryError
            || throwable is StackOverflowError
        ) return false
    }
    val low = errorText.trim().lowercase(Locale.ROOT)
    if (low.isEmpty()) return false
    val critTokens = listOf(
        "nullpointerexception", "classcastexception", "indexoutofboundsexception",
        "illegalstateexception", "outofmemoryerror", "stackoverflowerror",
        "abstractmethoderror", "nosuchmethoderror", "kotlinnullpointerexception"
    )
    if (critTokens.any { it in low }) return false

    val opKeywords = listOf(
        "not found", "não encontrado", "nao encontrado", "não encontrada", "nao encontrada",
        "invalid", "inválid", "too small", "muito pequeno", "grande demais",
        "corrupt", "corrompid", "truncated", "truncado", "cancel", "cancelad",
        "permission", "permiss", "access denied", "acesso negado",
        "insufficient", "espaço insuficiente", "espaco insuficiente", "no space", "disco cheio",
        "no valid", "nenhum arquivo", "nenhum disco", "nenhum pendrive",
        "no apa", "no hdl", "missing", "ausente", "not accessible", "inacessível", "inacessivel",
        "selecione", "select ", "choose ", "escolha ", "empty", "vazio", "vazia",
        "already exists", "já existe", "já está", "ja esta", "formato .vcd",
        "track file", "cue sheet", "bin file", "expected 'patch'", "boot elf",
        "memory card", "signature", "assinatura", "fat32", "4 gb", "4gb",
        "sha-256", "http ", "conexão", "conexao", "timeout", "timed out", "offline",
        "unsupported", "não suportad", "nao suportad", "read-only", "somente leitura",
        "does not exist", "não existe", "nao existe", "must be a different file",
        "could not locate", "could not extract", "save '", "not enough free space",
        "invalid game id", "invalid elf", "invalid source", "invalid destination", "compactado"
    )
    if (opKeywords.any { it in low }) return true

    val srcLow = source.lowercase(Locale.ROOT)
    if (throwable == null && listOf(
            "popstarter", "vcd", "memory card", "patcher", "iso", "zso",
            "usb", "opl", "capa", "art", "cheat", "apa", "hash", "patch #"
        ).any { it in srcLow }
    ) return true

    return false
}

object SysLogger {
    private val logs = CopyOnWriteArrayList<String>()
    private val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US)
    private val dtFmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
    private val sessionStartMs = System.currentTimeMillis()
    @Volatile
    var activeTab: String = "startup"
        private set
    private var sessionFile: File? = null
    private var appCtx: Context? = null
    private var headerWritten = false

    fun init(context: Context) {
        appCtx = context.applicationContext
        if (headerWritten) return
        headerWritten = true
        try {
            val dir = File(context.filesDir, "PS2Manager").apply { mkdirs() }
            sessionFile = File(dir, "session_detailed.log")
        } catch (_: Exception) {
        }
        val hdr = buildHeader(context)
        logs.addAll(0, hdr)
        try {
            sessionFile?.writeText(hdr.joinToString("\n") + "\n", Charsets.UTF_8)
        } catch (_: Exception) {
        }
        log("PS2Manager Mobile $APP_VERSION inicializado com log detalhado", "INFO", "BOOT")
    }

    private fun buildHeader(context: Context): List<String> {
        val list = mutableListOf(
            "========================================================================",
            "  PS2MANAGER MOBILE - LOG DETALHADO DE SESSÃO (DIAGNÓSTICO COMPLETO)",
            "========================================================================",
            "Início da Sessão : ${synchronized(dtFmt) { dtFmt.format(Date(sessionStartMs)) }}",
            "Versão App       : $APP_VERSION (Android APK)",
            "Aparelho         : ${Build.MANUFACTURER} ${Build.MODEL} (${Build.DEVICE})",
            "Android          : ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
            "Arquitetura ABI  : ${Build.SUPPORTED_ABIS?.joinToString(", ") ?: "arm"}"
        )
        try {
            val am = context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
            val mi = ActivityManager.MemoryInfo()
            am?.getMemoryInfo(mi)
            if (mi.totalMem > 0L) {
                val totGb = mi.totalMem / (1024.0 * 1024.0 * 1024.0)
                val avGb = mi.availMem / (1024.0 * 1024.0 * 1024.0)
                list.add(String.format(Locale.US, "CPU / RAM        : %d cores | Total: %.2f GB | Livre: %.2f GB", Runtime.getRuntime().availableProcessors(), totGb, avGb))
            }
            val dm = context.resources.displayMetrics
            list.add("Tela             : ${dm.widthPixels}x${dm.heightPixels} (${dm.densityDpi} dpi)")
        } catch (_: Exception) {
        }
        list.add("========================================================================")
        return list
    }

    fun setActiveTab(tabKey: String) {
        val prev = activeTab
        activeTab = tabKey.ifBlank { "unknown" }
        if (prev != activeTab) {
            log("Troca de aba: $prev -> $activeTab", "NAV", "UI")
        }
    }

    fun log(msg: String, level: String = "INFO", component: String = "APP") {
        val ts = synchronized(fmt) { fmt.format(Date()) }
        val th = Thread.currentThread().name
        val entry = "[$ts] [${level.uppercase(Locale.US).padEnd(5)}] [$th] [Tab:$activeTab] [$component] $msg"
        logs.add(entry)
        if (logs.size > 3500) {
            try {
                logs.subList(15, 415).clear()
            } catch (_: Exception) {
            }
        }
        try {
            sessionFile?.appendText(entry + "\n", Charsets.UTF_8)
        } catch (_: Exception) {
        }
    }

    fun logEvent(component: String, action: String, details: String = "") {
        val full = if (details.isNotBlank()) "$action | $details" else action
        log(full, "EVENT", component)
    }

    private fun buildRuntimeSnapshot(): List<String> {
        val uptimeSec = max(0L, (System.currentTimeMillis() - sessionStartMs) / 1000L)
        val snap = mutableListOf(
            "",
            "--- SNAPSHOT DO SISTEMA NO MOMENTO DO RELATÓRIO ---",
            "Uptime da Sessão : ${uptimeSec}s",
            "Aba Ativa        : $activeTab",
            "Transfer Busy    : ${TransferLockManager.isBusy()}",
            "Threads Ativas   : ${Thread.activeCount()}",
            "Config Ativa     : theme=${Cfg.getString("theme")} | lang=${Cfg.getString("language")} | potato=${Cfg.isPotato()} | lib_games=${DataManager.library.size}"
        )
        try {
            val rt = Runtime.getRuntime()
            val usedMb = (rt.totalMemory() - rt.freeMemory()) / (1024 * 1024)
            val maxMb = rt.maxMemory() / (1024 * 1024)
            snap.add("Heap JVM         : ${usedMb}MB / ${maxMb}MB")
        } catch (_: Exception) {
        }
        return snap
    }

    fun buildCriticalReportLog(source: String, errorText: String, throwable: Throwable? = null): String {
        val tsNow = synchronized(dtFmt) { dtFmt.format(Date()) }
        val thName = Thread.currentThread().name
        val tbText = if (throwable != null) {
            val sw = StringWriter()
            throwable.printStackTrace(PrintWriter(sw))
            sw.toString().trim()
        } else ""

        val sb = StringBuilder()
        sb.appendLine("------ERRO AQUI-------")
        sb.appendLine("Timestamp   : $tsNow")
        sb.appendLine("Origem      : $source")
        sb.appendLine("Aba Ativa   : $activeTab")
        sb.appendLine("Thread      : $thName")
        sb.appendLine("Erro        : ${errorText.ifBlank { throwable?.message ?: "Erro crítico" }}")
        if (tbText.isNotBlank()) {
            sb.appendLine("Stacktrace Completo:")
            sb.appendLine(tbText)
        }
        sb.append("------FIM DO ERRO-------")
        val errBlock = sb.toString()

        logs.add(errBlock)
        try {
            sessionFile?.appendText("\n$errBlock\n", Charsets.UTF_8)
        } catch (_: Exception) {
        }

        val fullLines = ArrayList<String>(logs.size + 12)
        fullLines.addAll(logs)
        fullLines.addAll(buildRuntimeSnapshot())
        return fullLines.joinToString("\n")
    }

    fun getFullLogText(): String {
        val fullLines = ArrayList<String>(logs.size + 12)
        fullLines.addAll(logs)
        fullLines.addAll(buildRuntimeSnapshot())
        return fullLines.joinToString("\n")
    }

    fun export(context: Context): String? {
        val content = getFullLogText()
        return try {
            val dl = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            if (!dl.exists()) dl.mkdirs()
            val out = File(dl, "PS2Manager_Diagnostic_Report_${System.currentTimeMillis() / 1000}.log")
            out.writeText(content, Charsets.UTF_8)
            log("Log diagnóstico exportado para: ${out.absolutePath}", "INFO", "LOGGER")
            out.absolutePath
        } catch (_: Exception) {
            try {
                val out = File(context.filesDir, "PS2Manager_Diagnostic_Report_${System.currentTimeMillis() / 1000}.log")
                out.writeText(content, Charsets.UTF_8)
                out.absolutePath
            } catch (_: Exception) {
                null
            }
        }
    }
}

fun formatSize(bytesSize: Long): String {
    if (bytesSize <= 0L) return "0 B"
    var sz = bytesSize.toDouble()
    val units = arrayOf("B", "KB", "MB", "GB", "TB")
    for (u in units) {
        if (sz < 1024.0) return String.format(Locale.US, "%.2f %s", sz, u)
        sz /= 1024.0
    }
    return String.format(Locale.US, "%.2f PB", sz)
}

data class GameEntry(
    var path: String,
    var name: String,
    var id: String,
    var region: String,
    var sizeBytes: Long,
    var sizeStr: String,
    var format: String,
    var mediaType: String,
    var status: String = "EXCELLENT",
    var videoMode: String = "Auto",
    var resolution: String = "Default"
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("path", path)
        put("name", name)
        put("id", id)
        put("region", region)
        put("size_bytes", sizeBytes)
        put("size_str", sizeStr)
        put("format", format)
        put("media_type", mediaType)
        put("status", status)
        put("video_mode", videoMode)
        put("resolution", resolution)
    }

    companion object {
        fun fromJson(o: JSONObject): GameEntry = GameEntry(
            path = o.optString("path", ""),
            name = o.optString("name", "Unknown"),
            id = o.optString("id", "Unknown"),
            region = o.optString("region", "Unknown"),
            sizeBytes = o.optLong("size_bytes", 0L),
            sizeStr = o.optString("size_str", "0 B"),
            format = o.optString("format", "ISO"),
            mediaType = o.optString("media_type", "DVD"),
            status = o.optString("status", "EXCELLENT"),
            videoMode = o.optString("video_mode", "Auto"),
            resolution = o.optString("resolution", "Default")
        )
    }
}

object DataManager {
    lateinit var appDataDir: File
    private lateinit var dataFile: File

    val config = mutableMapOf<String, Any>(
        "theme" to "Midnight Neon",
        "christmas_mode" to true,
        "beta_studio_ui" to false,
        "beta_compact_density" to false,
        "beta_show_patch_panel" to true,
        "sound_enabled" to true,
        "tab_sound_enabled" to true,
        "custom_pcsx2_path" to "",
        "language" to "EN",
        "setup_done" to false,
        "ps2_model" to "SCPH-9000x",
        "ps2_type" to "SLIM",
        "ps2_play_method" to "USB OPL",
        "animations" to true,
        "anim_style" to "Slide",
        "laptop_mode" to false,
        "bgm_enabled" to true,
        "last_cht_folder" to "",
        "show_console" to false,
        "last_news_id" to 0,
        "seen_news_ids" to mutableListOf<Int>(),
        "bg_transparency" to 0,
        "bg_blur" to 0,
        "custom_bg_color" to "",
        "custom_bg_image" to "",
        "telemetry_mode" to "full",
        "telemetry_install_id" to "",
        "telemetry_user_num" to 0,
        "telemetry_first_open" to "",
        "telemetry_first_open_ts" to 0L,
        "telemetry_total_open_sec" to 0.0,
        "telemetry_sessions" to 0,
        "telemetry_tabs_time_json" to "{}",
        "telemetry_tabs_count_json" to "{}",
        "applied_patch_ids" to mutableListOf<Int>(),
        "last_patch_id" to 0,
        "installed_patch_version" to 0,
        "installed_patch_versions_json" to "{}",
        "downloaded_patch_versions_json" to "{}",
        "last_downloaded_patch_version" to 0,
        "patch_download_history_json" to "[]",
        "last_pending_patch_version" to 0,
        "last_pending_patch_id" to 0,
        "pending_apk_patch_version" to 0,
        "pending_apk_patch_id" to 0,
        "pending_apk_path" to "",
        "boot_patch_checked_version" to "",
        "boot_patch_verified_clean" to false,
        "my_feedbacks_json" to "[]"
    )

    val library = CopyOnWriteArrayList<GameEntry>()
    val hotfixStrings = java.util.concurrent.ConcurrentHashMap<String, String>()
    val hotfixFlags = java.util.concurrent.ConcurrentHashMap<String, Any>()

    fun init(context: Context) {
        appDataDir = File(context.filesDir, "PS2Manager").apply { mkdirs() }
        dataFile = File(appDataDir, "data.json")
        load()
        loadMobileHotfix()
        RemoteControlManager.confirmBuiltinPatchLevelOnBoot()
    }

    @Synchronized
    fun loadMobileHotfix() {
        hotfixStrings.clear()
        hotfixFlags.clear()
        if (!::appDataDir.isInitialized) return
        val candidates = listOf(
            File(appDataDir, "live_patch/mobile/hotfix.json"),
            File(appDataDir, "live_patch/hotfix.json")
        )
        for (f in candidates) {
            if (!f.exists()) continue
            try {
                val obj = JSONObject(f.readText(Charsets.UTF_8))
                val langCode = (config["language"] as? String) ?: "EN"
                obj.optJSONObject("strings")?.let { sObj ->
                    val it = sObj.keys()
                    while (it.hasNext()) {
                        val k = it.next()
                        val v = sObj.opt(k)
                        when (v) {
                            is String -> hotfixStrings[k] = v
                            is JSONObject -> {
                                val localized = v.optString(langCode, v.optString("EN", v.optString("PT_BR", "")))
                                if (localized.isNotEmpty()) hotfixStrings[k] = localized
                            }
                        }
                    }
                }
                obj.optJSONObject("flags")?.let { fObj ->
                    val it = fObj.keys()
                    while (it.hasNext()) {
                        val k = it.next()
                        hotfixFlags[k] = fObj.get(k)
                    }
                }
                SysLogger.logEvent("PATCH", "Mobile hotfix carregado", "strings=${hotfixStrings.size}, flags=${hotfixFlags.size}")
                break
            } catch (_: Exception) {
            }
        }
    }

    @Synchronized
    fun save() {
        if (!::dataFile.isInitialized) return
        try {
            val root = JSONObject()
            val cfgObj = JSONObject()
            for ((k, v) in config) {
                if (v is List<*>) {
                    val arr = JSONArray()
                    v.forEach { arr.put(it) }
                    cfgObj.put(k, arr)
                } else {
                    cfgObj.put(k, v)
                }
            }
            root.put("config", cfgObj)
            val libArr = JSONArray()
            for (g in library) {
                libArr.put(g.toJson())
            }
            root.put("library", libArr)
            val tmpFile = File(appDataDir, "data.json.${Thread.currentThread().id}.tmp")
            try {
                java.io.FileOutputStream(tmpFile).use { fos ->
                    fos.write(root.toString(2).toByteArray(Charsets.UTF_8))
                    fos.flush()
                    try { fos.fd.sync() } catch (_: Exception) {}
                }
                if (!tmpFile.renameTo(dataFile)) {
                    tmpFile.copyTo(dataFile, overwrite = true)
                    tmpFile.delete()
                }
            } finally {
                if (tmpFile.exists()) {
                    try { tmpFile.delete() } catch (_: Exception) {}
                }
            }
        } catch (_: Exception) {
        }
    }

    @Synchronized
    fun load() {
        if (!::dataFile.isInitialized || !dataFile.exists()) return
        try {
            val parsed = JSONObject(dataFile.readText(Charsets.UTF_8))
            val cfgObj = parsed.optJSONObject("config")
            if (cfgObj != null) {
                val keys = cfgObj.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    val v = cfgObj.get(k)
                    if (v is JSONArray) {
                        val list = mutableListOf<Int>()
                        for (i in 0 until v.length()) {
                            list.add(v.optInt(i))
                        }
                        config[k] = list
                    } else {
                        config[k] = v
                    }
                }
            }
            if (!LANGS.containsKey(config["language"] as? String ?: "")) {
                config["language"] = "EN"
            }
            if (!THEMES.containsKey(config["theme"] as? String ?: "")) {
                config["theme"] = "Midnight Neon"
            }
            if (!ANIM_STYLES.contains(config["anim_style"] as? String ?: "")) {
                config["anim_style"] = "Slide"
            }
            library.clear()
            val libArr = parsed.optJSONArray("library")
            if (libArr != null) {
                for (i in 0 until libArr.length()) {
                    val item = libArr.optJSONObject(i)
                    if (item != null) library.add(GameEntry.fromJson(item))
                }
            }
        } catch (_: Exception) {
        }
    }
}

object Cfg {
    private var palSig: String? = null
    private var palCache: Map<String, String>? = null

    val data: MutableMap<String, Any>
        get() = DataManager.config

    fun getString(key: String, def: String = ""): String = (data[key] as? String) ?: def
    fun getBoolean(key: String, def: Boolean = false): Boolean = when (val v = data[key]) {
        is Boolean -> v
        is Number -> v.toInt() != 0
        is String -> v.equals("true", true)
        else -> def
    }
    fun getInt(key: String, def: Int = 0): Int = when (val v = data[key]) {
        is Number -> v.toInt()
        is String -> v.toIntOrNull() ?: def
        else -> def
    }

    fun isPotato(): Boolean = getBoolean("laptop_mode", false)
    fun isChristmasMode(): Boolean = getBoolean("christmas_mode", true)
    fun isBetaStudioUi(): Boolean = getBoolean("beta_studio_ui", false)
    fun isBetaCompact(): Boolean = getBoolean("beta_compact_density", false)
    fun betaShowPatchPanel(): Boolean = getBoolean("beta_show_patch_panel", true)

    fun save() {
        palSig = null
        DataManager.save()
    }

    fun invalidatePalette() {
        palSig = null
    }

    private fun hexToRgb(h: String): IntArray? {
        val s = h.trim().removePrefix("#")
        if (s.length == 6) {
            return try {
                intArrayOf(s.substring(0, 2).toInt(16), s.substring(2, 4).toInt(16), s.substring(4, 6).toInt(16))
            } catch (_: Exception) {
                null
            }
        }
        return null
    }

    private fun rgbToHex(rgb: IntArray): String {
        val r = rgb[0].coerceIn(0, 255)
        val g = rgb[1].coerceIn(0, 255)
        val b = rgb[2].coerceIn(0, 255)
        return String.format(Locale.US, "#%02X%02X%02X", r, g, b)
    }

    private fun mix(c1: IntArray, c2: IntArray, ratio: Double): IntArray {
        return intArrayOf(
            (c1[0] * (1.0 - ratio) + c2[0] * ratio).roundToInt(),
            (c1[1] * (1.0 - ratio) + c2[1] * ratio).roundToInt(),
            (c1[2] * (1.0 - ratio) + c2[2] * ratio).roundToInt()
        )
    }

    private fun buildPalette(): Map<String, String> {
        var th = if (isChristmasMode()) "Natal" else getString("theme", "Midnight Neon")
        if (!THEMES.containsKey(th)) th = "Midnight Neon"
        val pal = THEMES[th]!!.toMutableMap()
        val isLight = (th == "Light")

        if (isBetaStudioUi() && !isChristmasMode()) {
            if (isLight) {
                pal["bg_main"] = "#EEF0F4"
                pal["bg_sidebar"] = "#E4E7ED"
                pal["card_base"] = "#F8F9FB"
                pal["card_hover"] = "#E6EAF2"
                pal["accent"] = "#1858C8"
                pal["accent_hover"] = "#1347A3"
                pal["text_main"] = "#141820"
                pal["text_muted"] = "#566070"
                pal["border"] = "#CDD3DE"
                pal["chip_bg"] = "#E1E6F0"
                pal["highlight"] = "#1858C8"
            } else if (th in listOf("Midnight Neon", "PS2 Classic", "Dark")) {
                pal["bg_main"] = "#101318"
                pal["bg_sidebar"] = "#0B0D11"
                pal["card_base"] = "#161A22"
                pal["card_hover"] = "#1E2430"
                pal["accent"] = "#1E66E3"
                pal["accent_hover"] = "#1752BC"
                pal["text_main"] = "#E8ECF3"
                pal["text_muted"] = "#8792A2"
                pal["border"] = "#242B36"
                pal["chip_bg"] = "#1B212C"
                pal["highlight"] = "#5B9BFF"
            }
        }

        val cCol = getString("custom_bg_color", "").trim()
        val cImg = getString("custom_bg_image", "").trim()
        val blurPct = getInt("bg_blur", 0).coerceIn(0, 100)
        val transpPct = getInt("bg_transparency", 0).coerceIn(0, 100)

        var baseRgb = hexToRgb(cCol)
        if (baseRgb == null && cImg.isNotEmpty() && File(cImg).exists()) {
            try {
                val opts = BitmapFactory.Options().apply { inSampleSize = 16 }
                val bmp = BitmapFactory.decodeFile(cImg, opts)
                if (bmp != null) {
                    var rSum = 0L
                    var gSum = 0L
                    var bSum = 0L
                    var cnt = 0
                    val stepX = max(1, bmp.width / 8)
                    val stepY = max(1, bmp.height / 8)
                    for (x in 0 until bmp.width step stepX) {
                        for (y in 0 until bmp.height step stepY) {
                            val px = bmp.getPixel(x, y)
                            rSum += Color.red(px)
                            gSum += Color.green(px)
                            bSum += Color.blue(px)
                            cnt++
                        }
                    }
                    bmp.recycle()
                    if (cnt > 0) {
                        val avg = intArrayOf((rSum / cnt).toInt(), (gSum / cnt).toInt(), (bSum / cnt).toInt())
                        baseRgb = mix(avg, if (isLight) intArrayOf(240, 244, 248) else intArrayOf(8, 11, 18), 0.58)
                    }
                }
            } catch (_: Exception) {
            }
        }

        if (baseRgb == null && blurPct == 0 && transpPct == 0) {
            return pal
        }
        if (baseRgb == null) {
            baseRgb = hexToRgb(pal["bg_main"] ?: "#0D1017") ?: intArrayOf(9, 13, 22)
        }
        if (blurPct > 0) {
            val frost = if (isLight) intArrayOf(232, 238, 246) else intArrayOf(24, 30, 44)
            baseRgb = mix(baseRgb, frost, (blurPct / 100.0) * 0.34)
        }

        val lum = 0.299 * baseRgb[0] + 0.587 * baseRgb[1] + 0.114 * baseRgb[2]
        val lightSurface = lum > 155
        val sbRgb = mix(baseRgb, if (lightSurface) intArrayOf(215, 223, 234) else intArrayOf(2, 4, 8), 0.30)
        val elev = 0.14 * (1.0 - (transpPct / 100.0) * 0.55)
        val cardRgb = mix(baseRgb, intArrayOf(255, 255, 255), if (!lightSurface) elev else 0.45)
        val hoverRgb = mix(cardRgb, if (!lightSurface) intArrayOf(255, 255, 255) else intArrayOf(200, 212, 226), 0.08)
        val chipRgb = mix(cardRgb, hexToRgb(pal["accent"] ?: "#2563EB") ?: intArrayOf(59, 130, 246), 0.14)
        val brdRgb = mix(cardRgb, if (!lightSurface) intArrayOf(255, 255, 255) else intArrayOf(148, 163, 184), 0.16 + (blurPct / 100.0) * 0.10)

        pal["bg_main"] = rgbToHex(baseRgb)
        pal["bg_sidebar"] = rgbToHex(sbRgb)
        pal["card_base"] = rgbToHex(cardRgb)
        pal["card_hover"] = rgbToHex(hoverRgb)
        pal["chip_bg"] = rgbToHex(chipRgb)
        pal["border"] = rgbToHex(brdRgb)
        pal["text_main"] = if (lightSurface) "#0F172A" else "#F8FAFC"
        pal["text_muted"] = if (lightSurface) "#475569" else "#94A3B8"
        return pal
    }

    fun getColorHex(key: String): String {
        val sig = "${getString("theme")}|${isChristmasMode()}|${isBetaStudioUi()}|${getString("custom_bg_color")}|${getString("custom_bg_image")}|${getInt("bg_blur")}|${getInt("bg_transparency")}"
        if (sig != palSig || palCache == null) {
            palCache = buildPalette()
            palSig = sig
        }
        return palCache?.get(key) ?: "#000000"
    }

    fun getColorInt(key: String, applyTransparency: Boolean = false): Int {
        val base = try {
            Color.parseColor(getColorHex(key))
        } catch (_: Exception) {
            Color.BLACK
        }
        val tr = getInt("bg_transparency", 0).coerceIn(0, 100)
        val hasWall = getString("custom_bg_image", "").isNotEmpty()
        if (!applyTransparency || (tr == 0 && !hasWall)) return base
        val alphaFactor = if (hasWall) {
            (0.88 - (tr / 100.0) * 0.65).coerceIn(0.20, 0.94)
        } else {
            (1.0 - (tr / 100.0) * 0.72).coerceIn(0.25, 1.0)
        }
        val a = (255 * alphaFactor).roundToInt().coerceIn(45, 255)
        return Color.argb(a, Color.red(base), Color.green(base), Color.blue(base))
    }

    fun getRadiusDp(widgetType: String = "default"): Float {
        if (isPotato()) return 0f
        if (isBetaStudioUi()) return if (widgetType == "card") 4f else 3f
        return if (widgetType == "card") 8f else 6f
    }

    fun getBorderWidthDp(): Int = if (isPotato()) 0 else 1
}

fun t(key: String): String {
    DataManager.hotfixStrings[key]?.let { if (it.isNotEmpty()) return it }
    val langCode = Cfg.getString("language", "EN")
    val idx = LANGS[langCode] ?: 0
    val items = TRANSLATIONS[key] ?: return key
    return if (idx < items.size) items[idx] else items[0]
}

object TransferLockManager {
    @Volatile
    private var activeCount = 0
    private val lockFile: File
        get() = File(DataManager.appDataDir, "active_transfer.lock")

    fun isBusy(): Boolean = activeCount > 0

    @Synchronized
    fun acquire(taskDesc: String = "Operação em andamento") {
        activeCount++
        try {
            lockFile.writeText("TASK=$taskDesc\nTIME=${System.currentTimeMillis()}\n", Charsets.UTF_8)
        } catch (_: Exception) {
        }
    }

    @Synchronized
    fun release() {
        activeCount = max(0, activeCount - 1)
        if (activeCount == 0) {
            try {
                if (lockFile.exists()) lockFile.delete()
            } catch (_: Exception) {
            }
        }
    }

    fun hasInterruptedLock(): Boolean = try {
        lockFile.exists()
    } catch (_: Exception) {
        false
    }

    fun clearLock() {
        try {
            if (lockFile.exists()) lockFile.delete()
        } catch (_: Exception) {
        }
    }
}

object SoundFx {
    private var soundPool: SoundPool? = null
    private val pools = mutableMapOf<String, MutableList<Int>>()
    private val lastIdx = mutableMapOf<String, Int>()
    private val bgmAssets = mutableListOf<String>()
    private var lastBgmAsset: String = ""
    private var startupPlayed: Boolean = false
    private var bgmPlayer: MediaPlayer? = null
    private var appContext: Context? = null

    fun init(context: Context) {
        appContext = context.applicationContext
        try {
            val attrs = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_GAME)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build()
            val sp = SoundPool.Builder().setMaxStreams(6).setAudioAttributes(attrs).build()
            val am = context.assets
            val files = (am.list("sounds") ?: emptyArray()).sorted()

            fun loadCat(cat: String, prefixes: List<String>, exact: Set<String> = emptySet()) {
                val list = pools.getOrPut(cat) { mutableListOf() }
                for (fn in files) {
                    val low = fn.lowercase(Locale.ROOT)
                    if (!low.endsWith(".wav") && !low.endsWith(".ogg") && !low.endsWith(".mp3")) continue
                    if (low in exact || prefixes.any { low.startsWith(it) }) {
                        try {
                            am.openFd("sounds/$fn").use { afd ->
                                val id = sp.load(afd, 1)
                                if (id > 0) list.add(id)
                            }
                        } catch (_: Exception) {
                        }
                    }
                }
            }

            loadCat("click", listOf("click_"), setOf("sound_c.wav"))
            loadCat("tab", listOf("tab_"), setOf("sound_a.wav"))
            loadCat("confirm", listOf("confirm_"), setOf("sound_cc.wav"))
            loadCat("cancel", listOf("cancel_"), setOf("sound_ff.wav"))
            loadCat("success", listOf("success_"), setOf("sound_cc.wav"))
            loadCat("notify", listOf("notify_"), setOf("sound_e.wav"))
            loadCat("error", listOf("error_1", "error_2", "error_3"), setOf("sound_e.wav"))
            loadCat("error_critical", listOf("error_critical"))
            loadCat("usb_in", listOf("usb_in"))
            loadCat("usb_out", listOf("usb_out"))
            loadCat("startup", listOf("startup_"))

            bgmAssets.clear()
            for (fn in files) {
                val low = fn.lowercase(Locale.ROOT)
                if ((low.startsWith("bgm_") || low == "soundf.mp3") && (low.endsWith(".mp3") || low.endsWith(".ogg") || low.endsWith(".wav"))) {
                    bgmAssets.add("sounds/$fn")
                }
            }
            soundPool = sp
        } catch (_: Exception) {
        }
        syncFromConfig()
    }

    fun syncFromConfig() {
        val bgmOn = Cfg.getBoolean("bgm_enabled", true) && !Cfg.isPotato()
        updateBgm(bgmOn)
    }

    fun updateBgm(enable: Boolean) {
        val ctx = appContext ?: return
        try {
            if (enable && !Cfg.isPotato() && bgmAssets.isNotEmpty()) {
                if (bgmPlayer == null) {
                    val choices = bgmAssets.filter { it != lastBgmAsset }.ifEmpty { bgmAssets }
                    val chosen = choices.random()
                    lastBgmAsset = chosen
                    val afd = ctx.assets.openFd(chosen)
                    val mp = MediaPlayer()
                    mp.setDataSource(afd.fileDescriptor, afd.startOffset, afd.length)
                    afd.close()
                    mp.isLooping = true
                    mp.setVolume(0.28f, 0.28f)
                    mp.prepare()
                    mp.start()
                    bgmPlayer = mp
                } else if (bgmPlayer?.isPlaying == false) {
                    bgmPlayer?.start()
                }
            } else {
                if (bgmPlayer?.isPlaying == true) {
                    bgmPlayer?.pause()
                }
            }
        } catch (_: Exception) {
        }
    }

    fun pauseBgm() {
        try {
            if (bgmPlayer?.isPlaying == true) bgmPlayer?.pause()
        } catch (_: Exception) {
        }
    }

    private fun playPool(cat: String, vol: Float = 0.78f): Boolean {
        if (!Cfg.getBoolean("sound_enabled", true)) return false
        val list = pools[cat] ?: return false
        if (list.isEmpty()) return false
        val idx = if (list.size == 1) 0 else {
            val prev = lastIdx[cat] ?: -1
            val candidates = list.indices.filter { it != prev }
            candidates.random()
        }
        lastIdx[cat] = idx
        return try {
            soundPool?.play(list[idx], vol, vol, 1, 0, 1.0f)
            true
        } catch (_: Exception) {
            false
        }
    }

    fun playStartup() {
        if (startupPlayed) return
        startupPlayed = true
        playPool("startup", 0.50f)
    }

    fun playClick() { playPool("click", 0.72f) }
    fun playConfirm() { if (!playPool("confirm", 0.75f)) playClick() }

    fun playTab() {
        if (!Cfg.getBoolean("sound_enabled", true) || !Cfg.getBoolean("tab_sound_enabled", true)) return
        playPool("tab", 0.65f)
    }

    fun playCancel() { playPool("cancel", 0.72f) }
    fun playClose() { playPool("cancel", 0.78f) }
    fun playSuccess() { playPool("success", 0.75f) }
    fun playNotify() { playPool("notify", 0.72f) }
    fun playWarning() { if (!playPool("notify", 0.75f)) playPool("error", 0.75f) }
    fun playError() { playPool("error", 0.80f) }
    fun playCriticalError() { if (!playPool("error_critical", 0.65f)) playError() }
    fun playUsb(connected: Boolean = true) {
        if (!playPool(if (connected) "usb_in" else "usb_out", 0.80f)) {
            if (connected) playSuccess() else playClick()
        }
    }
}

object GameAnalyzer {
    val REGION_MAP = mapOf(
        "SLUS" to "USA", "SCUS" to "USA", "SLES" to "Europe", "SCES" to "Europe",
        "SLPS" to "Japan", "SLPM" to "Japan", "SCPS" to "Japan", "SCAJ" to "Asia", "SLKA" to "Korea"
    )
    private val ID_REGEX = Regex("([Ss][LClc][UEPAKuepak][SMJAsmja][_\\-]?\\d{3}\\.?\\d{2})")
    private val PREFIX_CLEAN_REGEX = Regex("^[Ss][LClc][UEPAKuepak][SMJAsmja][_\\-]\\d{3}\\.\\d{2}\\.")

    fun extractGameId(filePath: String): String {
        val f = File(filePath)
        val mName = ID_REGEX.find(f.name)
        if (mName != null) {
            var raw = mName.groupValues[1].uppercase(Locale.US).replace('_', '-').replace(".", "")
            if (raw.length == 9 && raw[4] != '-') {
                raw = raw.substring(0, 4) + "-" + raw.substring(4)
            }
            return raw
        }
        if (f.exists() && f.isFile) {
            try {
                RandomAccessFile(f, "r").use { raf ->
                    // 1) Fast ISO9660 PVD + root directory SYSTEM.CNF inspection
                    if (raf.length() > 20L * 2048L) {
                        raf.seek(16L * 2048L)
                        val pvd = ByteArray(2048)
                        raf.readFully(pvd)
                        if (String(pvd, 1, 5, Charsets.US_ASCII) == "CD001") {
                            val rootLba = ((pvd[158].toLong() and 0xFF)) or
                                ((pvd[159].toLong() and 0xFF) shl 8) or
                                ((pvd[160].toLong() and 0xFF) shl 16) or
                                ((pvd[161].toLong() and 0xFF) shl 24)
                            if (rootLba in 16..65536 && (rootLba * 2048L + 2048L) <= raf.length()) {
                                raf.seek(rootLba * 2048L)
                                val rootDir = ByteArray(4096.coerceAtMost((raf.length() - rootLba * 2048L).toInt()))
                                raf.readFully(rootDir)
                                val rootStr = String(rootDir, Charsets.ISO_8859_1)
                                val mRoot = ID_REGEX.find(rootStr)
                                if (mRoot != null) {
                                    var raw = mRoot.groupValues[1].uppercase(Locale.US).replace('_', '-').replace(".", "")
                                    if (raw.length == 9 && raw[4] != '-') {
                                        raw = raw.substring(0, 4) + "-" + raw.substring(4)
                                    }
                                    return raw
                                }
                            }
                        }
                    }
                    // 2) Fallback: scan first 1.5 MB
                    raf.seek(0)
                    val readLen = min(raf.length(), 1536L * 1024L).toInt()
                    val buf = ByteArray(readLen)
                    raf.readFully(buf)
                    val latin = String(buf, Charsets.ISO_8859_1)
                    val match = ID_REGEX.find(latin)
                    if (match != null) {
                        var raw = match.groupValues[1].uppercase(Locale.US).replace('_', '-').replace(".", "")
                        if (raw.length == 9 && raw[4] != '-') {
                            raw = raw.substring(0, 4) + "-" + raw.substring(4)
                        }
                        return raw
                    }
                }
            } catch (_: Exception) {
            }
        }
        return "Unknown"
    }

    fun cleanDisplayTitle(filename: String): String {
        val base = filename.substringBeforeLast('.')
        val stripped = PREFIX_CLEAN_REGEX.replace(base, "")
        val cleaned = stripped.replace('_', ' ').trim()
        return cleaned.ifEmpty { base }
    }

    fun analyze(filePath: String): GameEntry {
        val f = File(filePath)
        val size = if (f.exists()) f.length() else 0L
        val ext = f.extension.uppercase(Locale.US).ifEmpty { "ISO" }
        val gameId = extractGameId(filePath)
        val reg = if (gameId != "Unknown" && gameId.length >= 4) {
            REGION_MAP[gameId.substring(0, 4)] ?: "Unknown"
        } else "Unknown"
        val mediaType = if (size < 700L * 1024L * 1024L) "CD" else "DVD"
        return GameEntry(
            path = f.absolutePath,
            name = cleanDisplayTitle(f.name),
            id = gameId,
            region = reg,
            sizeBytes = size,
            sizeStr = formatSize(size),
            format = ext,
            mediaType = mediaType,
            status = if (gameId == "Unknown") "BAD" else "EXCELLENT"
        )
    }
}

class LibraryManager {
    val games: CopyOnWriteArrayList<GameEntry>
        get() = DataManager.library

    private var lastSyncTs = 0L

    init {
        syncDrives(force = true)
    }

    fun syncDrives(force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && (now - lastSyncTs) < 3000L) return
        lastSyncTs = now
        var changed = false
        val valid = games.filter { it.path.isNotEmpty() && File(it.path).exists() }
        if (valid.size != games.size) {
            games.clear()
            games.addAll(valid)
            changed = true
        }
        // Automatically scan connected USB OTG Pendrives (DVD, CD, POPS, and ul.cfg)
        try {
            val usbDrives = com.ps2manager.app.workers.DriveManager.getRemovableDrives(force = false)
            for (d in usbDrives) {
                val root = File(d.mountpoint)
                if (!root.exists()) continue
                val children = root.listFiles() ?: emptyArray()
                for (subName in listOf("DVD", "CD", "POPS")) {
                    val folder = children.firstOrNull { it.isDirectory && it.name.equals(subName, ignoreCase = true) }
                        ?: File(root, subName)
                    if (folder.isDirectory) {
                        folder.listFiles()?.forEach { f ->
                            if (f.isFile) {
                                val low = f.name.lowercase(Locale.US)
                                if (low.endsWith(".iso") || low.endsWith(".zso") || low.endsWith(".bin") || low.endsWith(".vcd")) {
                                    if (games.none { it.path.equals(f.absolutePath, ignoreCase = true) }) {
                                        games.add(GameAnalyzer.analyze(f.absolutePath))
                                        changed = true
                                    }
                                }
                            }
                        }
                    }
                }
                // Also detect USBUtil split games (ul.cfg) on the Pendrive root
                val ulCfg = children.firstOrNull { it.isFile && it.name.equals("ul.cfg", ignoreCase = true) } ?: File(root, "ul.cfg")
                if (ulCfg.isFile && ulCfg.length() >= 64L) {
                    val buf = ulCfg.readBytes()
                    val recCount = (buf.size / 64).coerceAtMost(500)
                    for (i in 0 until recCount) {
                        val off = i * 64
                        val rawName = String(buf, off, 32, Charsets.US_ASCII).substringBefore('\u0000').trim()
                        val rawImg = String(buf, off + 32, 15, Charsets.US_ASCII).substringBefore('\u0000').trim()
                        val parts = buf[off + 47].toInt() and 0xFF
                        val gameId = if (rawImg.startsWith("ul.", true)) rawImg.substring(3) else rawImg
                        if (rawName.isNotEmpty() && gameId.isNotEmpty()) {
                            val virtualPath = File(root, "$rawImg.00").absolutePath
                            if (games.none { it.id.equals(gameId, ignoreCase = true) && it.path.startsWith(root.absolutePath) }) {
                                val partSize = children.filter { it.name.endsWith(".$gameId.00", true) || it.name.contains(gameId, true) }
                                    .sumOf { it.length() }
                                val totalSz = if (partSize > 0L) partSize else (parts.toLong() * 1024L * 1024L * 1024L)
                                val reg = if (gameId.length >= 4) (GameAnalyzer.REGION_MAP[gameId.substring(0, 4).uppercase(Locale.US)] ?: "Unknown") else "Unknown"
                                games.add(
                                    GameEntry(
                                        path = virtualPath,
                                        name = rawName,
                                        id = gameId,
                                        region = reg,
                                        sizeBytes = totalSz,
                                        sizeStr = formatSize(totalSz),
                                        format = "UL.CFG ($parts pts)",
                                        mediaType = "DVD",
                                        status = "EXCELLENT"
                                    )
                                )
                                changed = true
                            }
                        }
                    }
                }
            }
        } catch (_: Exception) {
        }
        if (changed) {
            DataManager.save()
        }
    }

    fun add(entry: GameEntry): Boolean {
        val existingIdx = games.indexOfFirst { it.path.equals(entry.path, ignoreCase = true) }
        if (existingIdx >= 0) {
            val old = games[existingIdx]
            entry.videoMode = old.videoMode
            entry.resolution = old.resolution
            games[existingIdx] = entry
            DataManager.save()
            return false
        }
        games.add(entry)
        DataManager.save()
        return true
    }

    fun scanDirectory(folderPath: String): Int {
        val root = File(folderPath)
        if (!root.exists() || !root.isDirectory) return 0
        var added = 0
        root.walkTopDown().maxDepth(5).forEach { f ->
            if (f.isFile) {
                val low = f.name.lowercase(Locale.US)
                if (low.endsWith(".iso") || low.endsWith(".zso") || low.endsWith(".bin")) {
                    try {
                        if (add(GameAnalyzer.analyze(f.absolutePath))) {
                            added++
                        }
                    } catch (_: Exception) {
                    }
                }
            }
        }
        DataManager.save()
        return added
    }
}

data class RemoteNotice(
    val id: Int,
    val k: String,
    val m: String,
    val v: String
)

object RemoteNoticeClient {
    private const val FEED_ID = "6c47a70795044230ec17716c77757e3d"
    const val RELEASES_URL = "https://github.com/jujubs4002/PS2Manager/releases"

    private val dispatchedIds = mutableSetOf<Int>()
    @Volatile
    private var watcherStarted = false
    private val executor = Executors.newSingleThreadExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())

    private fun normVer(v: String): String = v.trim().lowercase(Locale.US).removePrefix("v")

    @Suppress("UNCHECKED_CAST")
    private fun seenState(): Pair<Int, Set<Int>> {
        val lastSeen = Cfg.getInt("last_news_id", 0)
        val rawList = (Cfg.data["seen_news_ids"] as? List<*>) ?: emptyList<Any>()
        val set = rawList.mapNotNull {
            when (it) {
                is Number -> it.toInt()
                is String -> it.toIntOrNull()
                else -> null
            }
        }.toSet()
        return lastSeen to set
    }

    @Synchronized
    fun markSeen(newsId: Int) {
        if (newsId <= 0) return
        dispatchedIds.add(newsId)
        val (curLast, seenSet) = seenState()
        val seenList = seenSet.toMutableList()
        var changed = false
        if (newsId > curLast) {
            Cfg.data["last_news_id"] = newsId
            changed = true
        }
        if (!seenList.contains(newsId)) {
            seenList.add(newsId)
            Cfg.data["seen_news_ids"] = seenList.takeLast(40).toMutableList()
            changed = true
        }
        if (changed) {
            Cfg.save()
        }
    }

    @Synchronized
    fun parsePayload(rawText: String?): RemoteNotice? {
        if (rawText.isNullOrBlank()) return null
        return try {
            val data = JSONObject(rawText)
            val plat = data.optString("p", data.optString("platform", "")).trim().lowercase(Locale.US)
            if (plat.isNotEmpty() && plat !in listOf("all", "both", "mobile", "android")) return null
            val newsId = data.optInt("id", 0)
            if (newsId <= 0) return null
            val (lastSeen, seenSet) = seenState()
            if (newsId <= lastSeen || seenSet.contains(newsId)) return null

            val kind = data.optString("k", "").trim().lowercase(Locale.US)
            if (kind !in listOf("new", "update", "warn", "warnuu")) return null

            if (kind == "update") {
                val ver = data.optString("v", "").trim().take(40)
                val nv = normVer(ver)
                if (ver.isEmpty() || nv == normVer(APP_VERSION) || nv == "1.08.1" || nv == "1.08") return null
                RemoteNotice(id = newsId, k = "update", m = "", v = ver)
            } else {
                val msg = data.optString("m", "").trim().take(1200)
                if (msg.isEmpty()) return null
                RemoteNotice(id = newsId, k = kind, m = msg, v = "")
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun httpGetText(urlStr: String, acceptHeader: String? = null): String? {
        var conn: HttpURLConnection? = null
        return try {
            conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                connectTimeout = 5000
                readTimeout = 5000
                requestMethod = "GET"
                useCaches = false
                setRequestProperty("User-Agent", "PS2Manager/$APP_VERSION")
                setRequestProperty("Cache-Control", "no-cache, no-store, max-age=0")
                setRequestProperty("Pragma", "no-cache")
                if (acceptHeader != null) {
                    setRequestProperty("Accept", acceptHeader)
                }
            }
            if (conn.responseCode == 200) {
                conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            } else null
        } catch (_: Exception) {
            null
        } finally {
            try {
                conn?.disconnect()
            } catch (_: Exception) {
            }
        }
    }

    fun fetchSync(): RemoteNotice? {
        val tsMs = System.currentTimeMillis()
        val rawUrl = "https://gist.githubusercontent.com/jujubs4002/$FEED_ID/raw/News.json?_=$tsMs"
        val apiUrl = "https://api.github.com/gists/$FEED_ID?_=$tsMs"        val fbNotice: RemoteNotice? = null

        var content = httpGetText(rawUrl)
        if (content.isNullOrBlank()) {
            val apiBody = httpGetText(apiUrl, "application/vnd.github+json")
            if (!apiBody.isNullOrBlank()) {
                try {
                    val meta = JSONObject(apiBody)
                    val files = meta.optJSONObject("files")
                    if (files != null) {
                        val fObj = files.optJSONObject("News.json") ?: run {
                            val k = files.keys()
                            if (k.hasNext()) files.optJSONObject(k.next()) else null
                        }
                        content = fObj?.optString("content")
                    }
                } catch (_: Exception) {
                }
            }
        }
        val gistNotice = parsePayload(content)
        return when {
            fbNotice != null && gistNotice != null -> if (fbNotice.id >= gistNotice.id) fbNotice else gistNotice
            else -> fbNotice ?: gistNotice
        }
    }

    @Synchronized
    fun claimDispatch(notice: RemoteNotice?): Boolean {
        if (notice == null) return false
        val (lastSeen, seenSet) = seenState()
        if (notice.id <= 0 || notice.id <= lastSeen || seenSet.contains(notice.id) || dispatchedIds.contains(notice.id)) {
            return false
        }
        dispatchedIds.add(notice.id)
        return true
    }

    fun fetchAsync(onFound: (RemoteNotice) -> Unit) {
        executor.execute {
            val notice = fetchSync()
            if (claimDispatch(notice) && notice != null) {
                mainHandler.post { onFound(notice) }
            }
        }
    }

    fun startLiveWatcher(isSetupActive: () -> Boolean, onFound: (RemoteNotice) -> Unit) {
        if (watcherStarted) return
        watcherStarted = true
        Thread({
            while (true) {
                try {
                    Thread.sleep(if (Cfg.isPotato()) 10000L else 6000L)
                    if (!isSetupActive()) {
                        val notice = fetchSync()
                        if (claimDispatch(notice) && notice != null) {
                            mainHandler.post { onFound(notice) }
                        }
                    }
                } catch (_: Exception) {
                }
            }
        }, "PS2Manager-NewsWatcher").apply {
            isDaemon = true
            start()
        }
    }
}
