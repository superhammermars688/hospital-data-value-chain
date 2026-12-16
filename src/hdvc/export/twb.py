"""The Tableau workbook format: what the two dashboards of bi/dashboards/ share.

A packaged workbook (.twbx) is a zip file with the workbook, an XML document (.twb), and its
data. Tableau Public accepts only extracts, so the rows go in as one .hyper file, written with
the Tableau Hyper API (Apache-2.0, optional dependency `pip install -e ".[tableau]"`); the same
rows lie next to the workbook as CSV. Whether a workbook opens and looks right, only Tableau itself
can show (bi/dashboards/README.md).
"""

from __future__ import annotations

import csv
import io
import re
import tempfile
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

# Columns as (caption, type), and rows. The types are string, date, real, integer and count. A count
# is an integer that counts cases, visits or nights: none may lie below the small-cell limit (D-059).
Columns = list[tuple[str, str]]
Table = tuple[Columns, list[tuple]]

INK, MUTED, GRID = "#0f172a", "#64748b", "#e2e8f0"


def attr(text) -> str:
    return quoteattr(str(text))


# ------------------------------------------------------------------------------------ data

def check(file: str, table: Table, least: int) -> None:
    """Anyone can download the data behind a workbook on Tableau Public, so no count may be too small."""
    cols, rows = table
    counts = [i for i, (_, ty) in enumerate(cols) if ty == "count"]
    if not rows or min(r[i] for r in rows for i in counts) < least:
        raise ValueError(f"{file}: empty, or a row covers fewer than {least} cases")


def to_csv(cols: Columns, rows: list[tuple]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([c for c, _ in cols])
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def to_hyper(name: str, data: dict[str, Table]) -> bytes:
    """One extract with a table per file, in the schema Tableau itself uses ("Extract")."""
    try:
        import tableauhyperapi as h
    except ImportError as e:
        raise RuntimeError('the Tableau export needs the Hyper API: pip install -e ".[tableau]"') from e
    types = {"string": h.SqlType.text(), "date": h.SqlType.date(), "real": h.SqlType.double(),
             "integer": h.SqlType.big_int(), "count": h.SqlType.big_int()}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{name}.hyper"
        with (h.HyperProcess(telemetry=h.Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, user_agent="hdvc",
                             parameters={"log_dir": tmp}) as server,
              h.Connection(server.endpoint, path, h.CreateMode.CREATE_AND_REPLACE) as con):
            con.catalog.create_schema("Extract")
            for file, (cols, rows) in data.items():
                table = h.TableDefinition(h.TableName("Extract", file.removesuffix(".csv")),
                                          [h.TableDefinition.Column(c, types[t]) for c, t in cols])
                con.catalog.create_table(table)
                with h.Inserter(con, table) as ins:
                    ins.add_rows([[float(v) if t == "real" else v for v, (_, t) in zip(r, cols, strict=True)] for r in rows])
                    ins.execute()
        return path.read_bytes()


def write(out: Path, name: str, data: dict[str, Table], xml: str) -> bool:
    """Write the data files and the packaged workbook into `out`. An extract holds the time it was
    made, so a workbook whose rows and layout are the same as before is left alone (returns False)."""
    twbx, twb = out / f"{name}.twbx", xml.encode("utf-8")
    rows = {out / "data" / n: to_csv(*d) for n, d in data.items()}
    if twbx.exists() and all(p.exists() and p.read_bytes() == body for p, body in rows.items()):
        with zipfile.ZipFile(twbx) as z:
            if f"{name}.twb" in z.namelist() and z.read(f"{name}.twb") == twb:
                return False
    files = {f"{name}.twb": twb, f"Data/{name}/{name}.hyper": to_hyper(name, data)}
    (out / "data").mkdir(parents=True, exist_ok=True)
    for p, body in rows.items():
        p.write_bytes(body)
    with zipfile.ZipFile(twbx, "w", zipfile.ZIP_DEFLATED) as z:
        for member, body in files.items():
            info = zipfile.ZipInfo(member, date_time=(2025, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, body)
    return True


# ---------------------------------------------------------------------------- data sources

# How a sheet uses a field: as it is, summed up, its smallest value, its month, or a calculated
# field that is a ratio or a class of sums ("User" in the file format).
HOW = {"none": "None", "sum": "Sum", "min": "Min", "mn": "Month", "usr": "User"}


class Source:
    """One table of the extract as a Tableau data source.

    calcs: calculated fields, name -> (type, formula); a formula may use other calculated fields.
    colours: a field, how it is used, and a colour for each of its values."""

    def __init__(self, workbook: str, file: str, cols: Columns, formats: dict[str, str],
                 colours: tuple[str, str, dict[str, str]] | None = None, calcs: dict[str, tuple[str, str]] | None = None):
        self.workbook, self.formats = workbook, formats
        self.cols = {name: "integer" if ty == "count" else ty for name, ty in cols}
        self.colours, self.calcs = colours, calcs or {}
        self.stem = file.removesuffix(".csv")
        self.id = f"federated.{self.stem}"
        self.caption = self.stem.replace("_", " ").capitalize()

    def _type(self, name: str) -> str:
        return self.calcs[name][0] if name in self.calcs else self.cols[name]

    def column(self, name: str) -> str:
        ty = self._type(name)
        dim = name not in self.calcs and (ty in ("string", "date") or name.endswith("order"))
        kind = "nominal" if ty == "string" else "ordinal" if dim else "quantitative"
        fmt = f" default-format={attr(self.formats[name])}" if name in self.formats else ""
        head = f"<column datatype='{ty}'{fmt} name={attr(f'[{name}]')} role='{'dimension' if dim else 'measure'}' type='{kind}'"
        return f"{head}><calculation class='tableau' formula={attr(self.calcs[name][1])} /></column>" if name in self.calcs else f"{head} />"

    def needs(self, name: str) -> list[str]:
        """A field and, for a calculated field, every field its formula uses."""
        if name not in self.calcs:
            return [name]
        return [name] + [n for f in re.findall(r"\[([^\]]+)\]", self.calcs[name][1]) for n in self.needs(f)]

    def _instance(self, name: str, how: str) -> tuple[str, str]:
        kind = "nk" if self._type(name) == "string" else "ok" if how in ("none", "mn") else "qk"
        return f"[{how}:{name}:{kind}]", {"nk": "nominal", "ok": "ordinal", "qk": "quantitative"}[kind]

    def instance(self, name: str, how: str) -> str:
        """The field as a sheet uses it."""
        key, kind = self._instance(name, how)
        return f"<column-instance column={attr(f'[{name}]')} derivation='{HOW[how]}' name={attr(key)} pivot='key' type='{kind}' />"

    def ref(self, name: str, how: str) -> str:
        return f"[{self.id}].{self._instance(name, how)[0]}"

    def xml(self) -> str:
        conn = f"hyper.{self.stem}"
        return (f"<datasource caption={attr(self.caption)} inline='true' name={attr(self.id)} version='18.1'>"
                f"<connection class='federated'><named-connections><named-connection caption={attr(self.stem)} name={attr(conn)}>"
                f"<connection authentication='auth-none' author-locale='en_US' class='hyper' "
                f"dbname='Data/{self.workbook}/{self.workbook}.hyper' "
                f"default-settings='yes' schema='Extract' server='' sslmode='' tablename={attr(self.stem)} "
                f"username='tableau_internal_user' /></named-connection></named-connections>"
                f"<relation connection={attr(conn)} name={attr(self.stem)} table={attr(f'[Extract].[{self.stem}]')} type='table' />"
                f"</connection><aliases enabled='yes' />"
                + "".join(self.column(c) for c in [*self.cols, *self.calcs])
                + (self.instance(*self.colours[:2]) if self.colours else "")
                # Tableau does not open a workbook without the two percentages.
                + "<layout dim-ordering='alphabetic' dim-percentage='0.5' measure-ordering='alphabetic' "
                  "measure-percentage='0.4' show-structure='true' />"
                + self.palette() + "</datasource>")

    def palette(self) -> str:
        """Colours of a field's values. Tableau keeps them with the data source, not with the sheet."""
        if not self.colours:
            return ""
        field, how, colours = self.colours
        maps = "".join(f"<map to='{c}'><bucket>&quot;{escape(v)}&quot;</bucket></map>" for v, c in colours.items())
        return (f"<style><style-rule element='mark'><encoding attr='color' field={attr(self._instance(field, how)[0])} type='palette'>"
                f"{maps}</encoding></style-rule></style>")


# ----------------------------------------------------------------------------------- texts

def runs(*parts: tuple[str, dict]) -> str:
    """Formatted text; a field reference (starting with "<[") needs CDATA. Tableau writes a line break as Æ and a newline."""
    out = []
    for text, style in parts:
        attrs = "".join(f" {k}={attr(v)}" for k, v in style.items())
        body = f"<![CDATA[{text}]]>" if text.startswith("<[") else escape(text).replace("\n", "Æ&#10;")
        out.append(f"<run{attrs}>{body}</run>")
    return "<formatted-text>" + "".join(out) + "</formatted-text>"


LABEL = {"fontcolor": MUTED, "fontsize": "9"}
VALUE = {"fontcolor": INK, "fontsize": "9", "bold": "true"}
HEAD = {"fontcolor": INK, "fontsize": "11", "bold": "true"}


def tooltip(head: list[str], lines: list[tuple]) -> str:
    """Field references in bold, then a line for each label and its value; a third item is the upper end of a range."""
    parts: list[tuple[str, dict]] = []
    for i, h in enumerate(head):
        parts += ([(" · ", HEAD)] if i else []) + [(f"<{h}>", HEAD)]
    for label, *refs in lines:
        parts += [("\n", {}), (f"{label}: ", LABEL)]
        for i, ref in enumerate(refs):
            parts += ([(" to ", VALUE)] if i else []) + [(f"<{ref}>", VALUE)]
    return f"<customized-tooltip>{runs(*parts)}</customized-tooltip>"


def heading(title: str, subtitle: str) -> str:
    return runs((title, {"fontsize": "14", "bold": "true", "fontcolor": INK}), ("\n" + subtitle, {"fontsize": "10", "fontcolor": MUTED}))


# -------------------------------------------------------------------------- sheets, layout

class Workbook:
    """Puts the parts of one workbook together; its name seeds the identifiers, so a rerun gives the same file."""

    def __init__(self, name: str, dashboard: str, size: tuple[int, int] = (1400, 1000)):
        self.name, self.dashboard, self.size = name, dashboard, size

    def uid(self, key: str) -> str:
        return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, f"hdvc/{self.name}/{key}")).upper() + "}"

    def sheet(self, src: Source, name: str, title: str, uses: list[tuple[str, str]], *, sort: str = "", style: str,
              panes: str, rows: str, cols: str) -> str:
        """A worksheet. `uses` names its fields and how each is used; panes, rows and cols are given as XML."""
        fields = sorted({f for n, _ in uses for f in src.needs(n)})
        return (f"<worksheet name={attr(name)}>" + (f"<layout-options><title>{title}</title></layout-options>" if title else "")
                + f"<table><view><datasources><datasource caption={attr(src.caption)} name={attr(src.id)} /></datasources>"
                f"<datasource-dependencies datasource={attr(src.id)}>"
                + "".join(src.column(f) for f in fields)
                + "".join(sorted(src.instance(n, h) for n, h in uses))
                + f"</datasource-dependencies>{sort}<aggregation value='true' /></view>{style}<panes>{panes}</panes>"
                f"<rows>{escape(rows)}</rows><cols>{escape(cols)}</cols></table>"
                f"<simple-id uuid='{self.uid('sheet ' + name)}' /></worksheet>")

    def window(self, name: str, hidden: bool = False) -> str:
        edges = ("<edge name='left'><strip size='160'><card type='pages' /><card type='filters' /><card type='marks' /></strip></edge>"
                 "<edge name='top'><strip size='2147483647'><card type='columns' /></strip>"
                 "<strip size='2147483647'><card type='rows' /></strip><strip size='60'><card type='title' /></strip></edge>")
        return (f"<window class='worksheet'{' hidden=' + attr('true') if hidden else ''} name={attr(name)}><cards>{edges}</cards>"
                f"<viewpoint><zoom type='entire-view' /></viewpoint><simple-id uuid='{self.uid('window ' + name)}' /></window>")

    def document(self, sources: list[Source], actions: str, sheets: dict[str, str], zones: str, hidden: tuple[str, ...] = ()) -> str:
        """The workbook: data sources, actions, sheets (name -> XML), one dashboard, and a window for each of them."""
        w, h = self.size
        dash = (f"<dashboard name={attr(self.dashboard)}><style><style-rule element='table'>"
                "<format attr='background-color' value='#ffffff' /></style-rule></style>"
                f"<size maxheight='{h}' maxwidth='{w}' minheight='{h}' minwidth='{w}' sizing-mode='fixed' />"
                f"<zones>{zone(1, 0, 0, 100000, 100000, zones, type_v2='layout-basic')}</zones>"
                f"<simple-id uuid='{self.uid('dashboard')}' /></dashboard>")
        views = "".join(f"<viewpoint name={attr(s)}><zoom type='entire-view' /></viewpoint>" for s in sheets)
        windows = (f"<windows source-height='30'><window class='dashboard' maximized='true' name={attr(self.dashboard)}>"
                   f"<viewpoints>{views}</viewpoints><active id='-1' /><simple-id uuid='{self.uid('window dashboard')}' /></window>"
                   + "".join(self.window(s, s in hidden) for s in sheets) + "</windows>")
        return ("<?xml version='1.0' encoding='utf-8' ?>\n"
                "<workbook source-build='2024.1.0 (20241.24.0312.0830)' source-platform='mac' version='18.1' "
                "xmlns:user='http://www.tableausoftware.com/xml/user'>"
                # The parts of the file format newer than its base version that the workbooks use.
                "<document-format-change-manifest><SheetIdentifierTracking /><SortTagCleanup />"
                "<WindowsPersistSimpleIdentifiers /></document-format-change-manifest>"
                f"<datasources>{''.join(s.xml() for s in sources)}</datasources><actions>{actions}</actions>"
                f"<worksheets>{''.join(sheets.values())}</worksheets><dashboards>{dash}</dashboards>{windows}</workbook>\n")


def zone(i: int, x: int, y: int, w: int, h: int, inner: str = "", **attrs) -> str:
    """A rectangle of the dashboard, in 100,000ths of its width and height."""
    extra = "".join(f" {k.replace('_', '-')}={attr(v)}" for k, v in attrs.items())
    return f"<zone h='{h}' id='{i}' w='{w}' x='{x}' y='{y}'{extra}>{inner}</zone>"


def margin(n: int, background: str = "") -> str:
    fill = f"<format attr='background-color' value='{background}' />" if background else ""
    return (f"<zone-style><format attr='border-style' value='none' /><format attr='border-width' value='0' />"
            f"<format attr='margin' value='{n}' />{fill}</zone-style>")
