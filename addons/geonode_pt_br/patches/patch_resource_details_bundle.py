#!/usr/bin/env python3
"""Patch the GeoNode MapStore 5.1.0 resource-details bundle for PT-BR.

The 5.1.0 wheel does not ship the JavaScript source tree, so the regular source
patch cannot be applied inside the final GeoNode image. This script performs
the equivalent, narrowly-scoped transformation on the distributed chunk and
fails if the expected upstream code is not found exactly once.
"""
from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path


PORTUGUESE = r'/^pt(?:-|$)/i'
SHORT_DATE = 'DD/MM/YYYY'
DATE_TIME = f'{SHORT_DATE} HH:mm'
DEFAULT_SELECT = '"queryform.comboField.default_placeholder"'
MARKER = "gnLocalizeDefault"
REPLACEMENTS = (
    (
        "he=function(e,t){if(Array.isArray(e))",
        r'gnLocalizeDefault=function(e,t){var s=typeof e==="string"?e.trim().replace(/^<p>\s*|\s*<\/p>$/g,""):e,'
        'n=s==="No abstract provided"?"gnviewer.noAbstractProvided":'
        's==="No information provided"?"gnviewer.noInformationProvided":null,'
        "r=n&&t?(0,se.kA)(t,n):null;return r&&r!==n?r:e},"
        "he=function(e,t){if(Array.isArray(e))",
    ),
    (
        '}(e,fe)),n?{value:(0,se.kA)(t,n)}:{}),r?{items:he(r,t)}:{})',
        '}(e,fe)),n?{value:(0,se.kA)(t,n)}:'
        'Object.prototype.hasOwnProperty.call(e,"value")?'
        '{value:gnLocalizeDefault(e.value,t)}:{}),r?{items:he(r,t)}:{})',
    ),
    (
        "U=(0,C.R7)(f),F=",
        "U=(0,C.R7)(f),U=de(de({},U),{},{"
        "abstract:gnLocalizeDefault(null==U?void 0:U.abstract,null==t?void 0:t.messages),"
        "supplemental_information:gnLocalizeDefault("
        "null==U?void 0:U.supplemental_information,null==t?void 0:t.messages)"
        "}),F=",
    ),
    (
        'o().createElement(oe.A,{href:q({query:{f:U.resource_type}})},U.resource_type)'
        ':o().createElement(v.A,{component:"span",strong:!0},U.resource_type)',
        'o().createElement(oe.A,{href:q({query:{f:U.resource_type}})},'
        'o().createElement(p.A,{msgId:"gnviewer.".concat(U.resource_type)}))'
        ':o().createElement(v.A,{component:"span",strong:!0},'
        'o().createElement(p.A,{msgId:"gnviewer.".concat(U.resource_type)}))',
    ),
    (
        'B()(U.date).format("MMMM Do YYYY")',
        f'B()(U.date).format({PORTUGUESE}.test(B().locale())?"{SHORT_DATE}":"MMMM Do YYYY")',
    ),
)

PERMISSION_REPLACEMENT = (
    'createElement(f.Ay,{clearable:v,disabled:u||(null==s?void 0:s.length)<2,'
    'options:s.map(function(e){var t=e.value,r=e.labelId,n=e.label;'
    'return{value:t,label:n?o().createElement("span",null,n):o().createElement(a.A,{msgId:r})}})',
    'createElement(f.Ay,{clearable:v,disabled:u||(null==s?void 0:s.length)<2,'
    'placeholder:o().createElement(a.A,{msgId:"queryform.comboField.default_placeholder"}),'
    'options:s.map(function(e){var t=e.value,r=e.labelId,n=e.label;'
    'return{value:t,label:n&&!(n==="view"&&r==="gnviewer.viewPermission")?'
    'o().createElement("span",null,n):o().createElement(a.A,{msgId:r})}})',
)

UPLOAD_DATE_REPLACEMENT = (
    's()(e.created).format("MMMM Do YYYY, h:mm:ss a")',
    's()(e.created).format(/^pt(?:-|$)/i.test(s().locale())'
    f'?"{DATE_TIME}:ss":"MMMM Do YYYY, h:mm:ss a")',
)

ENTRYPOINT_LOCALIZATION = (
    ('placeholder:u.placeholderId,', f'placeholder:u.placeholderId||{DEFAULT_SELECT},'),
    (
        'a=e.format||"MMMM Do YYYY"',
        'a=gnResourceDateFormat(e.format)',
    ),
    (
        'c()(t).format(e.format||"MMMM Do YYYY")',
        'c()(t).format(gnResourceDateFormat(e.format))',
    ),
    (
        'var R={tab:function(e){var t=e.fields',
        f'function gnResourceDateFormat(e){{return {PORTUGUESE}.test(c().locale())'
        f'?({{"YYYY-MM-DD HH:mm":"{DATE_TIME}",LLL:"{DATE_TIME}"}}[e]||e||"{SHORT_DATE}")'
        ':e||"MMMM Do YYYY"}var R = {tab:function(e){var t=e.fields',
    ),
    (
        '"date"===f.type&&f.format&&y.value?a()(y.value).format(f.format):y.value',
        f'"date"===f.type&&y.value?{PORTUGUESE}.test(a().locale())'
        f'?a()(y.value).format(f.format==="MMM Do YY, h:mm:ss a"?"{DATE_TIME}:ss":f.format||"{SHORT_DATE}")'
        ':f.format?a()(y.value).format(f.format):y.value:y.value',
    ),
    (
        'time:!1,onChange:function(e){u(H({},l,h(e,"T00:00:00")))',
        'time:!1,format:gnDateFilterFormat,editFormat:gnDateFilterFormat,'
        'parse:gnDateFilterParse,onChange:function(e){u(H({},l,h(e,"T00:00:00")))',
    ),
    (
        'time:!1,onChange:function(e){u(H({},c,h(e,"T23:59:59")))',
        'time:!1,format:gnDateFilterFormat,editFormat:gnDateFilterFormat,'
        'parse:gnDateFilterParse,onChange:function(e){u(H({},c,h(e,"T23:59:59")))',
    ),
)
FILTER_DATE_MOMENT = re.compile(
    r'function h\(e,t\)\{var r=([\w$]+)\(\)\(e\);return r.isValid\(\)\?""\.concat'
    r'\(r.format\("YYYY-MM-DD"\)\)\.concat\(t\):null\}'
)
EDITOR_DATE_MOMENT = re.compile(
    r'time:!1,calendar:!0,value:s,onChange:function\(e\)\{var t=([\w$]+)\(\)'
)

ENTRYPOINT_REPLACEMENTS = (PERMISSION_REPLACEMENT, UPLOAD_DATE_REPLACEMENT, *ENTRYPOINT_LOCALIZATION)


def replace_once(text, old, new, path):
    if text.count(old) == 1:
        return text.replace(old, new)
    if text.count(new) == 1:
        return text
    raise SystemExit(f"falha: assinatura ausente ou duplicada em {path.name}: {old}")


def version_bundle_urls(path: Path) -> None:
    """Give the patched chunk and its entrypoints a distinct browser URL."""
    chunk_id = path.name.split(".", 1)[0]
    mapstore = path.parents[2]
    digest = hashlib.sha256(path.read_bytes())
    for name in ("gn-translations", "ms-translations"):
        digest.update((mapstore / name / "data.pt-BR.json").read_bytes())
    loader = re.compile(
        r'(\[e\]\|\|e\)\+"\."\+[A-Za-z_$][\w$]*\.h\(\)\+"\.chunk\.js")'
        rf'(?:\+\(e==={chunk_id}\?"\?ptbr=[0-9a-f]{{12}}":""\))?'
    )
    entrypoints = sorted(path.parent.glob("gn-*.js"))
    if not entrypoints:
        raise SystemExit("falha: nenhum ponto de entrada do MapStore encontrado")
    updates = {}
    for entrypoint in entrypoints:
        text = entrypoint.read_text(encoding="utf-8")
        for old, new in ENTRYPOINT_REPLACEMENTS:
            text = replace_once(text, old, new, entrypoint)
        if entrypoint.name in ("gn-catalogue.js", "gn-components.js", "gn-document.js", "gn-map.js"):
            text = replace_once(
                text, 'placeholder:P,onChange',
                f'placeholder:P||{DEFAULT_SELECT},onChange', entrypoint,
            )

        matches = list(FILTER_DATE_MOMENT.finditer(text))
        if len(matches) != 1:
            raise SystemExit(f"falha: formatador de filtro ausente ou duplicado em {entrypoint.name}")
        match = matches[0]
        date_options = (
            f'var gnDateFilterFormat={PORTUGUESE}.test({match[1]}().locale())?'
            f'"{SHORT_DATE}":void 0,gnDateFilterParse=gnDateFilterFormat?function(e){{'
            f'var t={match[1]}()(e,gnDateFilterFormat,!0);return t.isValid()?t.toDate():null'
            '}:void 0;'
        )
        if date_options not in text:
            text = text[:match.start()] + date_options + text[match.start():]

        # Change the displayed format while keeping the field's configured serialization.
        matches = list(EDITOR_DATE_MOMENT.finditer(text))
        if len(matches) != 1:
            raise SystemExit(f"falha: formatador do editor ausente ou duplicado em {entrypoint.name}")
        match = matches[0]
        is_portuguese = f'{PORTUGUESE}.test({match[1]}().locale())'
        text = replace_once(
            text, "format:i," + match[0],
            f'format:{is_portuguese}?"{SHORT_DATE}":i,'
            f'editFormat:{is_portuguese}?"{SHORT_DATE}":void 0,'
            f'parse:{is_portuguese}?function(e){{var t={match[1]}()(e,"{SHORT_DATE}",!0);'
            'return t.isValid()?t.toDate():null}:void 0,' + match[0],
            entrypoint,
        )

        # Hash the edited entrypoints without their previous cache suffix.
        text, count = loader.subn(r'\1', text)
        if count != 1:
            raise SystemExit(f"falha: encontrado(s) {count} carregador(es) em {entrypoint.name}")
        digest.update(text.encode("utf-8"))
        updates[entrypoint] = text

    suffix = f"ptbr={digest.hexdigest()[:12]}"
    versioned = f'+(e==={chunk_id}?"?{suffix}":"")'
    for entrypoint, text in updates.items():
        updated = loader.sub(lambda match: match[1] + versioned, text)
        entrypoint.write_text(updated, encoding="utf-8")
    version_file = path.parents[2] / "version.txt"
    base_version = version_file.read_text(encoding="utf-8").strip().split("&ptbr=", 1)[0]
    version_file.write_text(f"{base_version}&{suffix}", encoding="utf-8")


def patch_bundle(package_root: Path) -> Path:
    dist = package_root / "static" / "mapstore" / "dist" / "js"
    candidates = []
    already_patched = []
    for path in dist.glob("*.chunk.js"):
        text = path.read_text(encoding="utf-8")
        if all(old in text for old, _new in REPLACEMENTS):
            candidates.append((path, text))
        elif text.count(MARKER) == 4 and all(
            new in text for _old, new in REPLACEMENTS
        ):
            already_patched.append(path)

    if already_patched and not candidates:
        if len(already_patched) != 1:
            raise SystemExit(
                f"falha: {len(already_patched)} bundles parecem previamente corrigidos"
            )
        return already_patched[0]

    if len(candidates) != 1:
        raise SystemExit(
            f"falha: esperado 1 bundle compatível, encontrados {len(candidates)}"
        )

    path, text = candidates[0]
    for old, new in REPLACEMENTS:
        count = text.count(old)
        if count != 1:
            raise SystemExit(f"falha: trecho esperado {count} vezes em {path.name}")
        text = text.replace(old, new)

    if text.count(MARKER) != 4:
        raise SystemExit("falha: transformação incompleta do bundle")
    path.write_text(text, encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_root", type=Path)
    args = parser.parse_args()
    patched = patch_bundle(args.package_root)
    version_bundle_urls(patched)
    print(f"OK: bundle de propriedades corrigido: {patched}")


if __name__ == "__main__":
    main()
