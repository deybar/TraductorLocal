"""
Motor de Traducción 100% Local y Offline (Inglés <-> Español).
Carga directa de modelos CTranslate2 (INT8) + SentencePiece/BPE desde disco
sin importar paquetes pesados (torch/stanza) en tiempo de ejecución.
"""

import os
import re
import json
import threading
from pathlib import Path
from typing import Tuple, Optional, Callable, Dict, List, Any
import ctranslate2
import sentencepiece as spm


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ0-9\"'“‘(¿¡])")

# Prefijos estructurales de Markdown, sangrías, viñetas, listas numeradas, tareas y emojis iniciales
_EMOJI_CHAR_CLASS = (
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF"
    r"\u2B00-\u2BFF\u2190-\u21FF\u25A0-\u25FF\u2700-\u27BF]"
)
_LEADING_PREFIX_RE = re.compile(
    r"^(?P<indent>[ \t]*)"
    r"(?P<md>(?:(?:#{1,6}\s+)|(?:(?:>\s*)+)|(?:[-*+•▪▫◦]\s+\[[ xX]\]\s+)|(?:[-*+•▪▫◦]\s+)|(?:\d+[.)]\s+))*)"
    r"(?P<emoji>(?:" + _EMOJI_CHAR_CLASS + r"(?:\ufe0f|\u200d" + _EMOJI_CHAR_CLASS + r")*\s*)*)"
)
_INLINE_PROTECT_RE = re.compile(
    r"(`[^`\n]+`|https?://[^\s)\]>]+|"
    + _EMOJI_CHAR_CLASS
    + r"(?:\ufe0f|\u200d"
    + _EMOJI_CHAR_CLASS
    + r")*)"
)
_BOLD_LABEL_RE = re.compile(r"^\*\*([^*\n]+?)\*\*(\s*[:\-–—]\s*)(.+)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:\-\|]+\|?\s*$")
_HR_RE = re.compile(r"^\s*(?:[-*_]){3,}\s*$")


def _protect_inline_tokens(text: str) -> Tuple[str, Dict[str, str]]:
    """Protege código inline (`...`), URLs y emojis con marcadores seguros ZTOK{i}Z."""
    mapping: Dict[str, str] = {}

    def _repl(match):
        key = f"ZTOK{len(mapping)}Z"
        mapping[key] = match.group(0)
        return key

    return _INLINE_PROTECT_RE.sub(_repl, text), mapping


def _restore_inline_tokens(text: str, mapping: Dict[str, str]) -> str:
    if not mapping:
        return text
    out = text
    for key, val in mapping.items():
        # Tolerar cambios de mayúsculas/minúsculas o espacios accidentales en el token
        out = re.sub(rf"\b{re.escape(key)}\b", lambda _m, v=val: v, out, flags=re.IGNORECASE)
    return out


def split_sentences(text: str) -> List[str]:
    """
    Divide una línea en oraciones individuales para evitar que CTranslate2/Argos
    trunque el texto tras el primer punto en selecciones de múltiples oraciones.
    """
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return []
    protected = (
        clean.replace("e.g.", "e_g_")
        .replace("i.e.", "i_e_")
        .replace("Dr.", "Dr_")
        .replace("Mr.", "Mr_")
        .replace("Mrs.", "Mrs_")
        .replace("Ms.", "Ms_")
        .replace("Sr.", "Sr_")
        .replace("Sra.", "Sra_")
        .replace("vs.", "vs_")
    )
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(protected) if p.strip()]
    restored = [
        p.replace("e_g_", "e.g.")
        .replace("i_e_", "i.e.")
        .replace("Dr_", "Dr.")
        .replace("Mr_", "Mr.")
        .replace("Mrs_", "Mrs.")
        .replace("Ms_", "Ms.")
        .replace("Sr_", "Sr.")
        .replace("Sra_", "Sra.")
        .replace("vs_", "vs.")
        for p in parts
    ]
    return restored if restored else [clean]


class _FastSentencePieceTokenizer:
    """Tokenizador SentencePiece ligero sin dependencias externas."""
    def __init__(self, model_file: Path):
        self.processor = spm.SentencePieceProcessor(model_file=str(model_file))

    def encode(self, sentence: str) -> List[str]:
        return self.processor.encode(sentence, out_type=str)

    def decode(self, tokens: List[str]) -> str:
        return (
            self.processor.decode_pieces(tokens)
            .replace("▁", " ")
            .replace("_", " ")
        )


def _find_argos_model_dirs() -> Dict[Tuple[str, str], Path]:
    """Localiza directorios de paquetes Argos instalados directamente en disco."""
    search_roots = []
    local_app = os.environ.get("LOCALAPPDATA")
    app_data = os.environ.get("APPDATA")
    user_home = os.path.expanduser("~")

    if local_app:
        search_roots.append(Path(local_app) / "argos-translate" / "packages")
    search_roots.append(Path(user_home) / ".local" / "share" / "argos-translate" / "packages")
    if app_data:
        search_roots.append(Path(app_data) / "argos-translate" / "packages")

    found: Dict[Tuple[str, str], Path] = {}
    for root in search_roots:
        if not root.is_dir():
            continue
        for pkg_dir in root.iterdir():
            if not pkg_dir.is_dir():
                continue
            model_subdir = pkg_dir / "model"
            if not model_subdir.is_dir():
                continue

            from_code, to_code = None, None
            meta_file = pkg_dir / "metadata.json"
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    from_code = meta.get("from_code")
                    to_code = meta.get("to_code")
                except Exception:
                    pass

            if not (from_code and to_code):
                name_lower = pkg_dir.name.lower()
                if "en_es" in name_lower:
                    from_code, to_code = "en", "es"
                elif "es_en" in name_lower:
                    from_code, to_code = "es", "en"

            if (from_code, to_code) in (("en", "es"), ("es", "en")):
                if (pkg_dir / "sentencepiece.model").is_file() or (pkg_dir / "bpe.model").is_file():
                    found[(from_code, to_code)] = pkg_dir
    return found


def _build_tokenizer_for_pkg_dir(pkg_dir: Path, from_code: str, to_code: str):
    sp_path = pkg_dir / "sentencepiece.model"
    if sp_path.is_file():
        return _FastSentencePieceTokenizer(sp_path)

    bpe_path = pkg_dir / "bpe.model"
    if bpe_path.is_file():
        from argostranslate.tokenizer import BPETokenizer
        return BPETokenizer(bpe_path, from_code, to_code)

    return None


class LocalTranslator:
    def __init__(
        self,
        on_status_changed: Optional[Callable[[str], None]] = None,
        glossary_manager: Optional[Any] = None,
        protect_glossary_terms: bool = False,
    ):
        self.on_status_changed = on_status_changed
        self.glossary_manager = glossary_manager
        self.protect_glossary_terms = bool(protect_glossary_terms)
        self.is_ready = False
        self.is_loading = False

        self._en_es_tokenizer = None
        self._en_es_translator = None

        self._es_en_tokenizer = None
        self._es_en_translator = None

        self._lock = threading.Lock()

    def set_glossary_manager(self, manager: Optional[Any]):
        self.glossary_manager = manager

    def set_protect_glossary_terms(self, enabled: bool):
        self.protect_glossary_terms = bool(enabled)

    def _protect_glossary_in_text(self, text: str, mapping: Dict[str, str]) -> str:
        if not (self.protect_glossary_terms and self.glossary_manager and text):
            return text
        entries = self.glossary_manager.list_entries(only_enabled=True)
        terms = [e["term"] for e in entries if e.get("term") and len(e["term"].strip()) >= 2]
        if not terms:
            return text
        terms.sort(key=len, reverse=True)
        out = text
        for term in terms[:150]:
            pat = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
            def _repl(match, original_term=term):
                key = f"ZGLOS{len(mapping)}Z"
                mapping[key] = match.group(0) if original_term.islower() else original_term
                return key
            out = pat.sub(_repl, out)
        return out

    def update_status(self, msg: str):
        if self.on_status_changed:
            self.on_status_changed(msg)

    def initialize_models_async(self, callback: Optional[Callable[[bool, str], None]] = None):
        """Inicializa los modelos en segundo plano para no congelar la interfaz."""
        thread = threading.Thread(target=self._load_or_install_models, args=(callback,), daemon=True)
        thread.start()

    def _load_or_install_models(self, callback: Optional[Callable[[bool, str], None]] = None):
        with self._lock:
            if self.is_ready:
                if callback:
                    callback(True, "Modelos ya listos")
                return

            self.is_loading = True
            try:
                self.update_status("Verificando modelos locales...")
                pkg_dirs = _find_argos_model_dirs()
                en_es_dir = pkg_dirs.get(("en", "es"))
                es_en_dir = pkg_dirs.get(("es", "en"))

                # Solo importar argostranslate.package si falta alguno en disco
                if not (en_es_dir and es_en_dir):
                    import argostranslate.package
                    self.update_status("Descargando modelos EN<->ES (solo la primera vez, ~80MB)...")
                    argostranslate.package.update_package_index()
                    available_packages = argostranslate.package.get_available_packages()

                    for pkg in available_packages:
                        if (pkg.from_code == "en" and pkg.to_code == "es" and not en_es_dir) or \
                           (pkg.from_code == "es" and pkg.to_code == "en" and not es_en_dir):
                            self.update_status(f"Instalando paquete local {pkg.from_code} -> {pkg.to_code}...")
                            download_path = pkg.download()
                            argostranslate.package.install_from_path(download_path)

                    pkg_dirs = _find_argos_model_dirs()
                    en_es_dir = pkg_dirs.get(("en", "es"))
                    es_en_dir = pkg_dirs.get(("es", "en"))

                if en_es_dir and es_en_dir:
                    self.update_status("Cargando traductores CTranslate2 en memoria...")
                    self._en_es_tokenizer = _build_tokenizer_for_pkg_dir(en_es_dir, "en", "es")
                    self._es_en_tokenizer = _build_tokenizer_for_pkg_dir(es_en_dir, "es", "en")

                    self._en_es_translator = ctranslate2.Translator(
                        str(en_es_dir / "model"),
                        device="cpu",
                        compute_type="default"
                    )
                    self._es_en_translator = ctranslate2.Translator(
                        str(es_en_dir / "model"),
                        device="cpu",
                        compute_type="default"
                    )

                    if self._en_es_tokenizer and self._es_en_tokenizer:
                        self.is_ready = True
                        self.is_loading = False
                        self.update_status("Modelos locales listos (100% Offline)")
                        if callback:
                            callback(True, "Modelos cargados correctamente")
                        return

                self.is_ready = False
                self.is_loading = False
                err = "No se pudieron inicializar los idiomas locales EN/ES."
                self.update_status(err)
                if callback:
                    callback(False, err)

            except Exception as e:
                self.is_ready = False
                self.is_loading = False
                err = f"Error al cargar modelos: {str(e)}"
                self.update_status(err)
                if callback:
                    callback(False, err)

    def detect_language(self, text: str) -> str:
        """
        Detección rápida y ligera entre Español e Inglés sin depender de internet.
        Utiliza frecuencias de caracteres y palabras clave comunes.
        """
        text_lower = text.lower()
        words = set("".join(c if c.isalnum() else " " for c in text_lower).split())

        es_words = {
            "el", "la", "de", "que", "y", "a", "en", "un", "ser", "se", "no", "haber",
            "por", "con", "su", "para", "como", "estar", "tener", "le", "lo",
            "todo", "pero", "más", "mas", "hacer", "o", "poder", "este", "ya", "otro",
            "esta", "está", "estos", "estas", "del", "al", "los", "las", "una", "unos", "unas"
        }

        en_words = {
            "the", "be", "to", "of", "and", "a", "in", "that", "have", "i", "it",
            "for", "not", "on", "with", "he", "as", "you", "do", "at", "this", "but",
            "his", "by", "from", "they", "we", "say", "her", "she", "or", "an",
            "will", "my", "one", "all", "would", "there", "their", "what", "so", "up", "out"
        }

        spanish_chars = set("áéíóúüñ¿¡")
        if any(c in text_lower for c in spanish_chars):
            return "es"

        es_count = sum(1 for w in words if w in es_words)
        en_count = sum(1 for w in words if w in en_words)

        if es_count > en_count:
            return "es"
        elif en_count > es_count:
            return "en"

        return "en"

    def translate(self, text: str, force_source: Optional[str] = None) -> Tuple[str, str, str]:
        """
        Traduce el texto localmente por lotes (batch) preservando formato Markdown:
        - Sangrías, encabezados (#), viñetas (-, *, •), listas numeradas (1.), tareas (- [ ]), citas (>)
        - Emojis iniciales e internos, código inline (`...`), bloques de código (```...```), URLs y tablas (|...|)
        - Etiquetas en negrita (**Etiqueta:** texto)
        Retorna: (texto_traducido, idioma_origen, idioma_destino)
        """
        if not text or not text.strip():
            return "", "en", "es"

        # Mantener sangría inicial en las líneas; solo limpiar saltos de línea extremos
        raw_text = text.strip("\r\n")
        source_lang = force_source if force_source in ("en", "es") else self.detect_language(raw_text)
        target_lang = "es" if source_lang == "en" else "en"

        if not self.is_ready:
            self._load_or_install_models()
            if not self.is_ready:
                return "[Modelo no disponible aún. Estado: cargando...]", source_lang, target_lang

        try:
            if source_lang == "en":
                tokenizer = self._en_es_tokenizer
                translator = self._en_es_translator
            else:
                tokenizer = self._es_en_tokenizer
                translator = self._es_en_translator

            lines = raw_text.replace("\r\n", "\n").split("\n")

            # Cada segmento traducible registra cómo reconstruirse en su línea destino
            batch_tokens: List[List[str]] = []
            segment_specs: List[Dict[str, object]] = []
            # Estructura por línea para reconstrucción fiel
            line_plans: List[Dict[str, object]] = []

            in_code_block = False

            def _enqueue_text(line_idx: int, slot: str, raw_piece: str):
                protected, mapping = _protect_inline_tokens(raw_piece)
                protected = self._protect_glossary_in_text(protected, mapping)
                sents = split_sentences(protected)
                if not sents:
                    return
                for sent in sents:
                    segment_specs.append({
                        "line_idx": line_idx,
                        "slot": slot,
                        "mapping": mapping,
                    })
                    batch_tokens.append(tokenizer.encode(sent))

            for idx, line in enumerate(lines):
                stripped = line.strip()

                # 1. Bloques de código delimitados (```): preservar intactos
                if stripped.startswith("```"):
                    in_code_block = not in_code_block
                    line_plans.append({"kind": "verbatim", "text": line})
                    continue

                if in_code_block or not stripped or _HR_RE.match(line):
                    line_plans.append({"kind": "verbatim", "text": line})
                    continue

                # 2. Tablas Markdown (| col1 | col2 |)
                if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
                    if _TABLE_SEP_RE.match(stripped):
                        line_plans.append({"kind": "verbatim", "text": line})
                        continue
                    indent = line[: len(line) - len(line.lstrip(" \t"))]
                    cells = [c.strip() for c in stripped.strip("|").split("|")]
                    plan = {"kind": "table", "indent": indent, "cells": [[] for _ in cells], "raw_cells": cells}
                    line_plans.append(plan)
                    for c_idx, cell in enumerate(cells):
                        if cell and not _TABLE_SEP_RE.match(cell):
                            _enqueue_text(idx, f"cell_{c_idx}", cell)
                    continue

                # 3. Extraer sangría + prefijo Markdown (#, -, *, 1., >, - [x]) + emojis iniciales
                m = _LEADING_PREFIX_RE.match(line)
                prefix = m.group(0) if m else ""
                body = line[len(prefix):]

                if not body.strip():
                    line_plans.append({"kind": "verbatim", "text": line})
                    continue

                # 4. Patrón frecuente en Markdown: **Etiqueta:** descripción
                bm = _BOLD_LABEL_RE.match(body.strip())
                if bm:
                    label_txt, sep_txt, rest_txt = bm.group(1), bm.group(2), bm.group(3)
                    line_plans.append({
                        "kind": "bold_label",
                        "prefix": prefix,
                        "sep": sep_txt,
                        "label_parts": [],
                        "rest_parts": [],
                    })
                    _enqueue_text(idx, "label", label_txt)
                    _enqueue_text(idx, "rest", rest_txt)
                    continue

                # 5. Línea estándar (conservando negrita total **...** si envuelve toda la línea)
                body_strip = body.strip()
                wrap_start, wrap_end = "", ""
                if body_strip.startswith("**") and body_strip.endswith("**") and len(body_strip) > 4 and body_strip.count("**") == 2:
                    wrap_start, wrap_end = "**", "**"
                    body_strip = body_strip[2:-2].strip()
                elif body_strip.startswith("*") and body_strip.endswith("*") and len(body_strip) > 2 and body_strip.count("*") == 2:
                    wrap_start, wrap_end = "*", "*"
                    body_strip = body_strip[1:-1].strip()

                line_plans.append({
                    "kind": "normal",
                    "prefix": prefix,
                    "wrap_start": wrap_start,
                    "wrap_end": wrap_end,
                    "parts": [],
                })
                _enqueue_text(idx, "body", body_strip)

            if batch_tokens:
                results = translator.translate_batch(batch_tokens, beam_size=3)
                for spec, res in zip(segment_specs, results):
                    hyp = res.hypotheses[0]
                    part = tokenizer.decode(hyp).strip()
                    part = _restore_inline_tokens(part, spec["mapping"])
                    if not part:
                        continue
                    plan = line_plans[spec["line_idx"]]
                    slot = spec["slot"]
                    if plan["kind"] == "normal":
                        plan["parts"].append(part)
                    elif plan["kind"] == "bold_label":
                        if slot == "label":
                            plan["label_parts"].append(part)
                        else:
                            plan["rest_parts"].append(part)
                    elif plan["kind"] == "table" and isinstance(slot, str) and slot.startswith("cell_"):
                        c_idx = int(slot.split("_", 1)[1])
                        plan["cells"][c_idx].append(part)

            out_lines: List[str] = []
            for plan in line_plans:
                kind = plan["kind"]
                if kind == "verbatim":
                    out_lines.append(plan["text"])
                elif kind == "normal":
                    body_tr = " ".join(plan["parts"]).strip()
                    out_lines.append(f"{plan['prefix']}{plan['wrap_start']}{body_tr}{plan['wrap_end']}")
                elif kind == "bold_label":
                    lbl_tr = " ".join(plan["label_parts"]).strip()
                    rest_tr = " ".join(plan["rest_parts"]).strip()
                    out_lines.append(f"{plan['prefix']}**{lbl_tr}**{plan['sep']}{rest_tr}")
                elif kind == "table":
                    rendered_cells = [
                        (" ".join(parts).strip() if parts else raw)
                        for parts, raw in zip(plan["cells"], plan["raw_cells"])
                    ]
                    out_lines.append(f"{plan['indent']}| " + " | ".join(rendered_cells) + " |")

            final_result = "\n".join(out_lines)
            return final_result, source_lang, target_lang

        except Exception as e:
            return f"[Error al traducir: {str(e)}]", source_lang, target_lang
