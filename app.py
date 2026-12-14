import os
import time
import pandas as pd
import gradio as gr
from google import genai
from pypdf import PdfReader

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

aliases = {
    "price": "unit_price",
    "qty": "quantity",
    "qnty": "quantity",
    "item name": "item",
}

def invoice_report(df):
    lines = ["فاتورة", "-" * 24]
    for _, row in df.iterrows():
        lines.append(
            f"{row['item']}: {row['quantity']} × {row['unit_price']} = {row['total']} جنيه"
        )
    lines.append("-" * 24)
    lines.append(f"الإجمالي: {df['total'].sum()} جنيه")
    return "\n".join(lines)

def make_invoice(csv_path, out_path=None):
    df = pd.read_csv(csv_path)
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.rename(columns={c: aliases.get(c, c) for c in df.columns})

    needed = ["item", "unit_price", "quantity"]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        return "ناقص أعمدة: " + ", ".join(missing) + "\nالأعمدة اللي عندك: " + ", ".join(df.columns)

    df["total"] = df["unit_price"] * df["quantity"]
    report = invoice_report(df)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report)
    return report

def ai_report(xlsx_path, out_path=None, tries=3):
    df = pd.read_excel(xlsx_path)
    df["الإجمالي"] = df["الكمية"] * df["السعر"]

    numbers = (
        f"إجمالي المبيعات: {df['الإجمالي'].sum()} جنيه\n"
        f"عدد الأصناف: {len(df)}\n"
        f"أعلى صنف: {df.loc[df['الإجمالي'].idxmax()]['المنتج']}\n"
        f"الجدول:\n{df.to_string(index=False)}"
    )

    prompt = (
        "إنت محلل أعمال. دي أرقام مبيعات محل صغير:\n\n" + numbers + "\n\n"
        "اكتب بالعربي 3 أسطر بالظبط: أهم حاجة في الأرقام، وخطر واحد، ونصيحة عملية.\n"
        "اعتمد على الأرقام دي بس، ومتخترعش أي رقم مش موجود."
    )

    reply = None
    for i in range(tries):
        try:
            reply = client.models.generate_content(model="gemini-3.8-flash", contents=prompt)
            break
        except Exception as e:
            print("محاولة", i + 1, "فشلت:", type(e).__name__)
            time.sleep(5)

    if reply is None:
        return "مقدرتش أكتب التحليل دلوقتي، جرّب تاني."

    report = numbers + "\n\n--- تحليل ---\n" + reply.text
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report)
    return report

def sales_page(file):
    if file is None:
        return "ارفع ملف إكسل الأول", None
    path = file if isinstance(file, str) else file.name
    out = "/tmp/report_out.txt"
    if os.path.exists(out):
        os.remove(out)
    try:
        report = ai_report(path, out)
    except Exception as e:
        return "مش عرفت أقرا الملف ده.\nالسبب: " + type(e).__name__, None
    if not os.path.exists(out):
        return report, None
    return report, out

def invoice_page(file):
    if file is None:
        return "ارفع ملف الشيت الأول", None
    path = file if isinstance(file, str) else file.name
    out = "/tmp/invoice_out.txt"
    return make_invoice(path, out), out

sales_ui = gr.Interface(
    fn=sales_page,
    inputs=gr.File(label="ارفع ملف إكسل (.xlsx)"),
    outputs=[gr.Textbox(label="التقرير", lines=20), gr.File(label="نزّل التقرير")],
    title="تقارير المبيعات",
    description="أعمدة مطلوبة: المنتج، الكمية، السعر",
)

invoice_ui = gr.Interface(
    fn=invoice_page,
    inputs=gr.File(label="ارفع شيت الفواتير (.csv)"),
    outputs=[gr.Textbox(label="الفاتورة", lines=20), gr.File(label="نزّل الفاتورة")],
    title="الفواتير",
    description="أعمدة مطلوبة: item، unit_price، quantity (أو price/qty)",
)

def pdf_summary(pdf_path, tries=3):
    reader = PdfReader(pdf_path)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    prompt = (
        "إنت محاسب. دي فاتورة مستخرجة من ملف PDF:\n\n" + text + "\n\n"
        "اكتب بالعربي 3 أسطر بالظبط: الإجمالي، وعدد البنود، وأي رقم مش واضح في الملف.\n"
        "اعتمد على النص ده بس، ومتخترعش أي رقم مش موجود."
    )

    reply = None
    for i in range(tries):
        try:
            reply = client.models.generate_content(model="gemini-3.8-flash", contents=prompt)
            break
        except Exception as e:
            print("محاولة", i + 1, "فشلت:", type(e).__name__)
            time.sleep(5)

    if reply is None:
        return "مقدرتش أحلل الملف دلوقتي."

    return reply.text


def pdf_page(file):
    if file is None:
        return "ارفع ملف PDF الأول"
    path = file if isinstance(file, str) else file.name
    try:
        return pdf_summary(path)
    except Exception as e:
        return "مش عرفت أقرا الملف ده.\nالسبب: " + type(e).__name__


pdf_ui = gr.Interface(
    fn=pdf_page,
    inputs=gr.File(label="ارفع فاتورة PDF"),
    outputs=gr.Textbox(label="تحليل الفاتورة", lines=20),
    title="فواتير PDF",
    description="ارفع فاتورة PDF وهو يطلع لك الإجمالي وعدد البنود",
)

# ===== تبويب: ملف إكسل فيه شيت لكل شهر -> تقرير إكسل (من غير ذكاء اصطناعي) =====

def clean_sales(df):
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all")

    need = ["المنتج", "الكمية", "السعر"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        return "الملف ناقص أعمدة: " + "، ".join(missing)

    df = df[need].dropna()
    df["الكمية"] = pd.to_numeric(df["الكمية"], errors="coerce")
    df["السعر"] = pd.to_numeric(df["السعر"], errors="coerce")
    return df.dropna()


def build_summary(path):
    sheets = pd.read_excel(path, sheet_name=None)

    rows = []
    notes = []
    grand = 0
    for name, df in sheets.items():
        df = clean_sales(df)
        if isinstance(df, str):
            notes.append(str(name) + ": " + df)
            continue
        sub = df["الكمية"].mul(df["السعر"]).sum()
        grand = grand + sub
        rows.append({"الشيت": name, "عدد الأصناف": len(df), "الإجمالي": sub})

    if len(rows) == 0:
        return None, notes

    rows.append({"الشيت": "الإجمالي الكلي", "عدد الأصناف": "", "الإجمالي": grand})
    return pd.DataFrame(rows), notes


def summary_text(summary):
    lines = []
    for _, row in summary.iterrows():
        if row["الشيت"] == "الإجمالي الكلي":
            lines.append("الإجمالي الكلي: " + str(row["الإجمالي"]))
        else:
            lines.append(
                str(row["الشيت"])
                + ": عدد الأصناف "
                + str(row["عدد الأصناف"])
                + "، الإجمالي "
                + str(row["الإجمالي"])
            )
    return "\n".join(lines)


def report_page(file):
    if file is None:
        return "ارفع ملف إكسل الأول", None
    path = file if isinstance(file, str) else file.name
    out = "/tmp/report_summary.xlsx"
    if os.path.exists(out):
        os.remove(out)
    try:
        summary, notes = build_summary(path)
    except Exception as e:
        return "مش عرفت أقرا الملف ده.\nالسبب: " + type(e).__name__, None

    if summary is None:
        if len(notes) == 0:
            return "مفيش شيت فيه البيانات المطلوبة.", None
        return "مفيش شيت فيه البيانات المطلوبة.\n\n" + "\n".join(notes), None

    summary.to_excel(out, index=False)
    text = summary_text(summary)
    if len(notes) > 0:
        text = text + "\n\nشيتات متخطية:\n" + "\n".join(notes)
    return text, out


report_ui = gr.Interface(
    fn=report_page,
    inputs=gr.File(label="ارفع ملف إكسل (.xlsx) فيه شيت لكل شهر"),
    outputs=[gr.Textbox(label="الملخص", lines=20), gr.File(label="نزّل التقرير (إكسل)")],
    title="تقرير إكسل",
    description="كل شيت = شهر. أعمدة مطلوبة في كل شيت: المنتج، الكمية، السعر",
)

app = gr.TabbedInterface(
    [sales_ui, invoice_ui, pdf_ui, report_ui],
    ["تقارير المبيعات", "الفواتير", "فواتير PDF", "تقرير إكسل"],
)
# ===== قفل بكلمة سر: مفيش حاجة تفتح قبل ما تتكتب كلمة السر =====
# كلمة السر بتتقرا من متغير بيئة اسمه APP_PASSWORD على Render.
# لو المتغير مش متظبط أو فاضي، التطبيق بيرفض يشتغل. مفيش كلمة سر احتياطية في الكود.
APP_PASSWORD = (os.environ.get("APP_PASSWORD") or "").strip()
if not APP_PASSWORD:
    raise SystemExit("APP_PASSWORD is not set. Refusing to start without a password.")


def check_login(username, password):
    return password == APP_PASSWORD


app.launch(
    server_name="0.0.0.0",
    server_port=int(os.environ.get("PORT", 7860)),
    auth=check_login,
    auth_message="ادخل كلمة السر عشان تفتح التطبيق",
)
