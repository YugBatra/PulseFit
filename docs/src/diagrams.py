"""Generate the ER diagram and the relational schema diagram with Graphviz.

    python docs/src/diagrams.py        (needs the `dot` executable)
"""
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Conceptual ER model (no foreign keys - those appear only after mapping)
# name: (attributes, weak?)   "_x" = key, "~x" = partial key, "/x" = derived,
#                             "+x" = composite, ">x" = component of the composite above
# ---------------------------------------------------------------------------
ENTITIES = {
    "Member": (["_member_id", "+name", ">first_name", ">last_name", "email (unique)",
                "date_of_birth", "gender", "phone", "joined_on", "/age"], False),
    "Trainer": (["_trainer_id", "+name", ">first_name", ">last_name", "email (unique)",
                 "phone", "specialization", "certification", "hired_on"], False),
    "AdminStaff": (["_admin_id", "+name", ">first_name", ">last_name", "email (unique)",
                    "position"], False),
    "FitnessGoal": (["_goal_id", "goal_type", "description", "target_value", "start_date",
                     "target_date", "status"], False),
    "HealthMetric": (["~recorded_at", "weight_kg", "height_cm", "resting_heart_rate",
                      "body_fat_pct", "notes"], True),
    "TrainerAvailability": (["_availability_id", "day_of_week", "specific_date",
                             "start_time", "end_time"], False),
    "Room": (["_room_id", "name (unique)", "room_type", "capacity"], False),
    "PTSession": (["_session_id", "start_time", "end_time", "status", "notes", "booked_at"],
                  False),
    "GroupClass": (["_class_id", "name", "description", "start_time", "end_time", "capacity",
                    "status", "/spots_taken"], False),
    "Equipment": (["_equipment_id", "name", "equipment_type", "status", "purchased_on"], False),
    "MaintenanceTicket": (["_ticket_id", "issue", "priority", "status", "assigned_to",
                           "reported_at", "resolved_at", "resolution_notes"], False),
    "Invoice": (["_invoice_id", "issued_on", "due_date", "status", "/total", "/balance"], False),
    "InvoiceLineItem": (["~line_no", "service_type", "description", "quantity", "unit_price",
                         "/amount"], True),
    "Payment": (["_payment_id", "amount", "method", "paid_at", "reference"], False),
}

# (name, left entity, left card, left total?, right entity, right card, right total?,
#  identifying?, relationship attributes)
RELATIONSHIPS = [
    ("SETS", "Member", "1", False, "FitnessGoal", "N", True, False, []),
    ("RECORDS", "Member", "1", False, "HealthMetric", "N", True, True, []),
    ("BOOKS", "Member", "1", False, "PTSession", "N", True, False, []),
    ("REGISTERS_FOR", "Member", "M", False, "GroupClass", "N", False, False, ["registered_at"]),
    ("BILLED_TO", "Member", "1", False, "Invoice", "N", True, False, []),
    ("DECLARES", "Trainer", "1", False, "TrainerAvailability", "N", True, False, []),
    ("CONDUCTS", "Trainer", "1", False, "PTSession", "N", True, False, []),
    ("TEACHES", "Trainer", "1", False, "GroupClass", "N", True, False, []),
    ("HOSTS_SESSION", "Room", "1", False, "PTSession", "N", True, False, []),
    ("HOSTS_CLASS", "Room", "1", False, "GroupClass", "N", True, False, []),
    ("HOUSES", "Room", "1", False, "Equipment", "N", True, False, []),
    ("CONCERNS", "Equipment", "1", False, "MaintenanceTicket", "N", True, False, []),
    ("REPORTS", "AdminStaff", "1", False, "MaintenanceTicket", "N", True, False, []),
    ("ISSUES", "AdminStaff", "1", False, "Invoice", "N", False, False, []),
    ("CONTAINS", "Invoice", "1", False, "InvoiceLineItem", "N", True, True, []),
    ("PAID_BY", "Invoice", "1", False, "Payment", "N", True, False, []),
    ("BILLS_SESSION", "PTSession", "1", False, "InvoiceLineItem", "1", False, False, []),
    ("BILLS_CLASS", "GroupClass", "1", False, "InvoiceLineItem", "N", False, False, []),
]

FONT = "Helvetica"

# Hand-planned positions (inches) so related entities sit together:
# people/health on the left, scheduling in the middle, facility on the right,
# billing along the bottom.
POS = {
    "FitnessGoal": (0, 19), "Trainer": (11, 21), "TrainerAvailability": (18.5, 21),
    "Member": (2, 13.5), "GroupClass": (7.5, 14.5), "PTSession": (14.5, 14.5),
    "HealthMetric": (-2, 8.5), "Room": (11, 9), "Equipment": (19, 9),
    "InvoiceLineItem": (6, 6.5), "Invoice": (2.5, 1.5), "Payment": (-3.5, 1.5),
    "AdminStaff": (11, 1), "MaintenanceTicket": (19, 1.5),
    "rel_SETS": (0.8, 16.5), "rel_RECORDS": (-0.5, 11), "rel_REGISTERS_FOR": (4.7, 17),
    "rel_BOOKS": (10.8, 12.3), "rel_BILLED_TO": (2.2, 6.5), "rel_DECLARES": (14.8, 21),
    "rel_CONDUCTS": (13.3, 18), "rel_TEACHES": (8.7, 18), "rel_HOSTS_SESSION": (14.6, 11.2),
    "rel_HOSTS_CLASS": (8.0, 9.0), "rel_HOUSES": (15, 9), "rel_CONCERNS": (19, 5.3),
    "rel_REPORTS": (15, 1.2), "rel_ISSUES": (6.8, 1.2), "rel_CONTAINS": (4.3, 3.9),
    "rel_PAID_BY": (-0.6, 1.5), "rel_BILLS_SESSION": (11.3, 6.3), "rel_BILLS_CLASS": (5.6, 10.3),
    "attr_REGISTERS_FOR_registered_at": (4.7, 18.6),
}


def pos(node):
    x, y = POS[node]
    return f'pos="{x * 0.72:.2f},{y * 0.78:.2f}!"'



def entity_label(name, attrs, weak):
    rows = []
    for a in attrs:
        if a.startswith("_"):
            cell = f"<U><B>{a[1:]}</B></U>"
        elif a.startswith("~"):
            cell = f"<U><I>{a[1:]}</I></U>  (partial key)"
        elif a.startswith("/"):
            cell = f"<I>{a[1:]}</I>  (derived)"
        elif a.startswith("+"):
            cell = f"{a[1:]}  (composite)"
        elif a.startswith(">"):
            cell = f"&#160;&#160;&#160;&#160;└ {a[1:]}"
        else:
            cell = a
        rows.append(f'<TR><TD ALIGN="LEFT" BALIGN="LEFT"><FONT POINT-SIZE="10">{cell}</FONT></TD></TR>')
    border = 3 if weak else 1
    header_bg = "#e8743b" if weak else "#0f6b4f"
    style = 'STYLE="ROUNDED"' if False else ""
    return (f'<<TABLE BORDER="{border}" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" '
            f'BGCOLOR="white" COLOR="#1c2421" {style}>'
            f'<TR><TD BGCOLOR="{header_bg}"><FONT COLOR="white" POINT-SIZE="12"><B>{name}</B>'
            f'{" (weak)" if weak else ""}</FONT></TD></TR>{"".join(rows)}</TABLE>>')


def er_dot():
    lines = [
        "graph ER {",
        f'  graph [layout=neato, overlap=true, splines=true, outputorder=edgesfirst,'
        f' fontname="{FONT}", pad=0.3, bgcolor="white", esep="+6"];',
        f'  node [fontname="{FONT}"]; edge [fontname="{FONT}", fontsize=12, color="#33413b"];',
    ]
    for name, (attrs, weak) in ENTITIES.items():
        lines.append(f'  "{name}" [shape=plain, {pos(name)}, label={entity_label(name, attrs, weak)}];')
    for (rel, left, lc, lt, right, rc, rt, ident, rattrs) in RELATIONSHIPS:
        node = f"rel_{rel}"
        lines.append(f'  "{node}" [shape=diamond, style=filled, fillcolor="#e3f1eb", {pos(node)}, '
                     f'peripheries={2 if ident else 1}, label="{rel}", fontsize=10, '
                     f'width=1.6, height=0.7, fixedsize=false];')
        for ent, card, total in ((left, lc, lt), (right, rc, rt)):
            color = '"#33413b:white:#33413b"' if total else '"#33413b"'
            pen = 1.2 if total else 1.2
            lines.append(f'  "{node}" -- "{ent}" [label=" {card} ", color={color}, '
                         f'penwidth={pen}, fontcolor="#b3261e", len=1.9];')
        for a in rattrs:
            lines.append(f'  "attr_{rel}_{a}" [shape=ellipse, label="{a}", fontsize=10, {pos(f"attr_{rel}_{a}")}, '
                         f'style=filled, fillcolor="#fff4e0"];')
            lines.append(f'  "{node}" -- "attr_{rel}_{a}" [len=1.0];')
    lines.append("}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Relational schema (after mapping) - built from the ORM metadata itself
# ---------------------------------------------------------------------------
def relational_dot():
    import sys
    sys.path.insert(0, str(OUT.parents[1]))
    from sqlalchemy.dialects import postgresql
    from models import Base

    lines = [
        "digraph R {",
        f'  graph [rankdir=LR, fontname="{FONT}", nodesep=0.3, ranksep=1.6, pad=0.3, splines=true];',
        f'  node [shape=plain, fontname="{FONT}"]; edge [color="#5f6b66", arrowhead=normal, arrowsize=0.7];',
    ]
    for table in Base.metadata.sorted_tables:
        fk_cols = {fk.parent.name for fk in table.foreign_keys}
        rows = []
        for col in table.columns:
            name = col.name
            if col.primary_key:
                name = f"<U><B>{name}</B></U>"
            if col.name in fk_cols:
                name = f"<I>{name}</I> (FK)"
            typ = col.type.compile(dialect=postgresql.dialect()).lower()
            typ = typ.replace("timestamp without time zone", "timestamp").replace(
                "time without time zone", "time")
            null = "" if col.nullable is False or col.primary_key else " ?"
            rows.append(f'<TR><TD ALIGN="LEFT" PORT="{col.name}"><FONT POINT-SIZE="10">{name}</FONT></TD>'
                        f'<TD ALIGN="LEFT" PORT="{col.name}_out"><FONT POINT-SIZE="9" COLOR="#5f6b66">{typ}{null}</FONT></TD></TR>')
        lines.append(
            f'  "{table.name}" [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" COLOR="#1c2421">'
            f'<TR><TD COLSPAN="2" BGCOLOR="#12241d"><FONT COLOR="white"><B>{table.name}</B></FONT></TD></TR>'
            f'{"".join(rows)}</TABLE>>];')
        for fk in table.foreign_keys:
            lines.append(f'  "{table.name}":"{fk.parent.name}_out":e -> '
                         f'"{fk.column.table.name}":"{fk.column.name}":w;')
    lines.append("}")
    return "\n".join(lines)


def render(dot_src: str, stem: str):
    (OUT / f"{stem}.dot").write_text(dot_src, encoding="utf-8", newline="\n")
    for fmt in ("svg", "png"):
        args = ["dot", f"-T{fmt}", str(OUT / f"{stem}.dot"), "-o", str(OUT / f"{stem}.{fmt}")]
        if fmt == "png":
            args.insert(1, "-Gdpi=170")
        subprocess.run(args, check=True)


if __name__ == "__main__":
    render(er_dot(), "er_diagram")
    render(relational_dot(), "relational_schema")
    print("diagrams written to", OUT)
