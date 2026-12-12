# 📋 Bitácora de Desarrollo y Hoja de Ruta (Roadmap)
## Proyecto: Traductor Local Offline (Selección con Ratón y Popup Flotante)

Esta bitácora establece el diagnóstico de arquitectura, el estado técnico, las deudas detectadas, el plan de trabajo evolutivo y el registro histórico de versiones del **Traductor de Texto Local**, integrado en la **Suite Macro de IA Local**.

---

## 🧭 1. Visión y Diagnóstico de Arquitectura (v1.0.0)

El proyecto proporciona traducción neuronal instantánea (Inglés ↔ Español) en cualquier ventana de Windows (navegadores web, documentos PDF, entornos de desarrollo, clientes de correo) mediante selección con el ratón, sin enviar jamás el contenido a servicios en la nube ni depender de conexión a internet.

### Fortalezas Clave
- **100% Privado y Confidencial:** Ejecución local mediante modelos cuantizados en `CTranslate2` y vocabularios `SentencePiece`.
- **Integración Nativa con Windows:** Monitoreo global no invasivo con `pynput` y simulación segura de copia con `pyperclip` (`Ctrl+C`).
- **Botón Flotante Discreto (`文A`):** Aparece suavemente al soltar el ratón tras una selección de texto sin interrumpir el flujo del usuario.
- **Popup Flotante Adaptativo:** Ventana sin bordes (*frameless*), auto-ajustable al tamaño del texto, arrastrable, con 5 temas visuales modernos y regulador de transparencia.
- **Control de Instancia Única:** Named Pipe / Socket local `TraductorLocal_SingleInstance_2026` para enfocar la app existente sin duplicar procesos.

---

## 🔍 2. Deudas Técnicas y Oportunidades de Mejora

| ID | Área | Descripción de la Oportunidad / Deuda | Prioridad |
|---|---|---|---|
| **DT-TL01** | **Historial / Memoria** | Persistencia opcional automática en `%LOCALAPPDATA%\SuiteIALocal\historial_traducciones.md` con formato Markdown y consulta rápida. | **Resuelto (v1.5.0 / Issue #1)** |
| **DT-TL02** | **Atajos de Teclado** | Atajo global configurable (`Ctrl+Alt+T`, `Ctrl+Shift+T`, `Ctrl+Alt+Q`, `Desactivado`) mediante `GlobalHotkeyManager` para traducir texto seleccionado sin clic flotante. | **Resuelto (v1.5.0 / Issue #1)** |
| **DT-TL03** | **OCR de Pantalla** | No traduce texto incrustado en imágenes o interfaces que bloquean el copiado nativo. | **Baja** |
| **DT-TL04** | **Pronunciación TTS** | Posibilidad de sintetizar el audio de la pronunciación de la frase en inglés localmente (ej: con Piper TTS o SAPI5 local). | **Baja** |
| **DT-TL05** | **Integración Macro** | Envío de términos técnicos y glosarios traducidos hacia el futuro frontend/dashboard de la suite. | **Alta** |

---

## 🗺️ 3. Plan de Trabajo y Fases de Evolución

```mermaid
flowchart LR
    Fase1["Fase 1: Estabilización y Macro-Ecosistema"] --> Fase2["Fase 2: Atajos y Memoria de Traducción"]
    Fase2 --> Fase3["Fase 3: Glosarios y Síntesis Vocal"]
    Fase3 --> Fase4["Fase 4: Frontend Unificado"]
```

### 🔹 Fase 1: Estandarización y Macro-Ecosistema (En Progreso)
- [x] Unificación de Git en rama `main` y control de versiones profesional.
- [x] Generación de suite completa de documentación técnica en carpeta `doc/`.
- [x] Sincronización del estándar de sockets IPC con `12_Lanzador-Apps-IA`.
- [x] Pruebas automatizadas de traducción y captura de ratón verificadas.

### 🔹 Fase 2: Atajos Globales y Memoria de Traducción
- [x] Atajo global de teclado configurable (`Ctrl+Alt+T`, `Ctrl+Shift+T`, `Ctrl+Alt+Q`) para traducir instantáneamente la selección.
- [x] Módulo `TranslationHistoryManager`: registro opcional de traducciones en formato Markdown (`.md`) en `%LOCALAPPDATA%\SuiteIALocal\historial_traducciones.md`.
- [ ] Función de "Favoritos" o "Vocabulario Guardado" para estudio de idiomas.

### 🔹 Fase 3: Glosarios Personalizados y Audio TTS Local
- [ ] Soporte para glosarios técnicos definidos por el usuario (ej: términos de programación o ingeniería que no deben traducirse literalmente).
- [ ] Motor de síntesis de voz (Text-to-Speech) 100% offline con pronunciación nativa en inglés.

### 🔹 Fase 4: Integración en el Dashboard Unificado de la Suite
- [ ] Conexión con el Frontend / Visor Macro para consultar historial de términos, estadísticas de palabras traducidas y fichas de repaso.

---

## 📝 4. Registro Histórico de Cambios (Changelog)

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/) y versionado semántico.

### [2.0.1] - 2026-12-11
#### Corregido y Mejorado
- **Carga de DLLs congeladas (`_sentencepiece` / `*.libs`):** Registro explícito de `_internal` y subdirectorios `*.libs` con `os.add_dll_directory` en `main.py`, resolviendo el `ImportError` cuando PyInstaller deduplica `msvcp140-*.dll` en `numpy.libs`.
- **Empaquetado ligero y endurecido:** Excluidas dependencias transitivas no usadas (`torch`, `spacy`, `stanza`, `thinc`, `blis`, `scipy`, `matplotlib`, `pytest`), añadidos metadatos `VERSIONINFO` + `--noupx` y validación CI `--check-imports`.
- **Licenciamiento OSS:** Incorporado archivo `LICENSE` (MIT) para habilitación de firma digital gratuita en Windows (SignPath Foundation).

### [2.0.0-dev] - 2026-12-10
#### Añadido (Empaquetado Windows y Producción)
- **Soporte Modo Congelado `.exe` (`theme_config.py`, `main.py`):** Persistencia segura de `config.json` y `traductor.log` bajo `%LOCALAPPDATA%\SuiteIALocal\TraductorLocal` cuando corre compilado con PyInstaller, más bandera CLI `--version`.
- **Pipeline de Compilación y GitHub Releases (`build/build_windows.py`, `build/installer.iss`, `.github/workflows/release-windows.yml`):** Generación reproducible de `TraductorLocal-win64-portable.zip`, instalador individual `TraductorLocal-Setup-<ver>.exe` sin permisos de Admin y `SHA256SUMS.txt` en `windows-latest`.

### [1.5.0] - 2026-12-10
#### Añadido (Issue #1 — Historial Markdown y Atajo Global)
- **Historial Persistente en Markdown (`history_manager.py`, `main.py`):** Nuevo gestor thread-safe `TranslationHistoryManager` que guarda las traducciones en `%LOCALAPPDATA%\SuiteIALocal\historial_traducciones.md` (opt-out desde `Guardar historial (.md)`) con botón de apertura directa y acceso desde la bandeja.
- **Atajo Global Configurable (`hotkey_manager.py`, `mouse_monitor.py`, `main.py`, `theme_config.py`):** Nuevo `GlobalHotkeyManager` con presets (`Ctrl+Alt+T`, `Ctrl+Shift+T`, `Ctrl+Alt+Q`, `Desactivado`) que captura de forma segura la selección activa y abre el popup o enfoca la ventana principal (`test_history_and_hotkey.py`).

### [1.4.0] - 2026-12-10
#### Añadido / Mejorado
- **Biblioteca Compartida de Glosario (`glossary_manager.py`, `glossary_dialog.py`, `translator_engine.py`, `main.py`):** Acceso directo desde la ventana principal a la biblioteca externa de la suite (`%LOCALAPPDATA%\SuiteIALocal\glosario\biblioteca_glosario.json`, exportable e importable) y opción `Conservar términos del glosario sin traducir` (`protect_glossary_terms`) mediante marcadores seguros `ZGLOS{i}Z`.
- **Modo Incógnito y Telemetría de Estado (`main.py`):** Opción en bandeja para ocultar alertas/notificaciones (`is_incognito`) y publicación atómica de estado (`active`/`paused`/`closed`) en `%LOCALAPPDATA%\SuiteIALocal\status_traductor_local.json` hacia el Widget Lanzador.
- **Guardián de Seguridad Pre-Commit (`scripts/security_precommit_check.py`, `.gitignore`):** Reglas estandarizadas contra fugas de configuración personal, glosarios privados, logs o secretos.

### [1.3.0] - 2026-12-02
#### Añadido / Mejorado
- **Traducción con Preservación de Formato Markdown (`translator_engine.py`):** Conserva sangrías anidadas, encabezados (`#`), viñetas (`-`, `*`, `•`), listas numeradas, checklists (`- [ ]`), citas (`>`), separadores (`---`), emojis iniciales/internos, código inline (`` `...` ``), URLs, bloques de código (` ``` `), etiquetas en negrita (`**Etiqueta:**`) y tablas Markdown (`|...|`).
- **Extracción HTML Enriquecido del Portapapeles (`mouse_monitor.py`):** Lectura nativa de `HTML Format` (`CF_HTML`) en Windows para reconstruir automáticamente el Markdown al seleccionar texto formateado desde navegadores web (GitHub, Notion, ChatGPT, Confluence, etc.) donde el texto plano pierde la estructura.
- **Renderizado Markdown y Botón `MD` en Popup (`popup_window.py`):** Detección y renderizado automático con `setMarkdown()`, auto-ajuste de tamaño para listas/bloques, botón **`MD`** para alternar entre vista formateada y texto crudo, y botón **`Copiar`** que copia el Markdown íntegro preservado.
- **Iconos Minimalistas en Trazos (`icons.py`) y Multi-Pantalla / Escritorios Virtuales (`window_utils.py`, `floating_button.py`, `popup_window.py`):** Iconos vectoriales 2× DPI (`swap`, `copy`/`check`, `pin`, `close`), recorte seguro en los 4 bordes para monitores secundarios con coordenadas negativas y rescate automático de ventana.

#### Corregido
- **Truncamiento de Oraciones Múltiples (`translator_engine.py`):** Añadido `split_sentences()` (EN y ES) para traducir oración por oración en un solo lote (`translate_batch`, `beam_size=3`) evitando que CTranslate2 corte el texto tras el primer punto.

### [1.2.0] - 2026-11-20
#### Mejorado
- **Arranque Directo CTranslate2 + SentencePiece:** Carga directa de modelos desde disco sin importar `torch` o `stanza` durante la inferencia, reduciendo significativamente el consumo de RAM y tiempo de inicio.
- **Traducción por Lotes (`translate_batch`):** Conservación fiel de párrafos y saltos de línea mediante `translate_batch(batch_tokens, beam_size=2)` en una sola pasada.
- **Captura de Ratón Blindada (`mouse_monitor.py`):** Bloqueo de concurrencia (`_capture_lock`), exclusión automática de arrastres sobre barra de título o scrollbar (`_is_window_chrome_drag`), espera reactiva mediante `GetClipboardSequenceNumber` y restauración automática del portapapeles previo del usuario.
- **Cierre Remoto Limpio (`QUIT`):** Soporte en `QLocalServer` para apagado ordenado desde el widget lanzador.

#### Corregido
- **Corrupción Numérica en Modelo `translate-es_en-1_9`:** Se comprobó que `compute_type="int8"` producía salidas repetitivas corruptas al traducir Español ➔ Inglés en CPU. Corregido fijando `compute_type="default"`.
- **Dependencias Unificadas:** Verificación e instalación de `pynput` y `pyperclip` en `.audio_translator_venv`.

### [1.1.0] - 2026-11-19
#### Añadido
- **Alineación con la Macro Suite de IA:** Normalización de la rama principal a `main`.
- **Suite de Documentación Técnica:** Incorporación de la carpeta `doc/` con arquitectura interna, flujo de captura, protocolo IPC, guía de uso e integración macro-sistema.
- **Bitácora Formal:** Creación de `BITACORA.md` con mapa de dependencias y backlog priorizado.

### [1.0.0] - 2026-11-12
#### Añadido
- Motor de traducción neuronal offline basado en CTranslate2 y ArgosTranslate (EN ↔ ES).
- Monitor global de selección de ratón (`pynput`) con detección de arrastre y doble clic.
- Botón flotante `文A` junto al cursor con temporizador de auto-ocultamiento.
- Ventana emergente (Popup) con auto-ajuste de tamaño, arrastre libre y regulador de opacidad.
- Soporte para 5 temas visuales: Oscuro Carbón, Oscuro Gris (Grafito), Oscuro Café (Moca Cálido), Oscuro Noche y Claro Suave (Nord).
- Control de instancia única vía `QLocalServer` (`TraductorLocal_SingleInstance_2026`).
- Lanzador silencioso en segundo plano (`iniciar.vbs`).
