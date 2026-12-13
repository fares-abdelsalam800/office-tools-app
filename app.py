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

app = gr.TabbedInterface([sales_ui, invoice_ui, pdf_ui], ["تقارير المبيعات", "الفواتير", "فواتير PDF"])
app.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
