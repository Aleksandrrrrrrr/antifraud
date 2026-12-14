from pathlib import Path
import subprocess
import sys

import pandas as pd
import plotly.express as px
import streamlit as st

BASE = Path(__file__).resolve().parent
SUBMISSION_PATH = BASE / "team_antifraud_stage1.csv"
REVIEW_PATH = BASE / "fraud_review.csv"
TRANSACTIONS_PATH = BASE / "transactions.csv"
CLIENTS_PATH = BASE / "clients.csv"
MERCHANTS_PATH = BASE / "merchants.csv"
SCRIPT_CANDIDATES = [
    BASE / "main_antifraud_updated.py",
    BASE / "main.py",
    BASE / "main (4).py",
]

st.set_page_config(
    page_title="VERICAS",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------- Theme ----------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    .stApp { background: #0b1120; color: #e5eaf3; }
    [data-testid="stSidebar"] { background: #101a2b; border-right: 1px solid #233149; }
    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #152238, #111c2e);
        border: 1px solid #263650; padding: 17px 18px; border-radius: 14px;
    }
    [data-testid="stMetricLabel"] { color: #9aabc3 !important; }
    [data-testid="stMetricValue"] { color: #f4f7fb !important; }
    div[data-testid="stDataFrame"] { border: 1px solid #263650; border-radius: 12px; }
    .hero {
        padding: 22px 26px; border: 1px solid #263650; border-radius: 18px;
        background: linear-gradient(120deg, #14243b, #101a2b 65%, #102a32);
        margin-bottom: 20px;
    }
    .hero-kicker { color: #54d6a0; font-size: 12px; font-weight: 700; letter-spacing: 1.6px; }
    .hero-title { color: #f4f7fb; font-size: 30px; font-weight: 700; margin: 5px 0; }
    .hero-sub { color: #9aabc3; font-size: 14px; }
    .section-title { color: #f4f7fb; font-size: 19px; font-weight: 700; margin: 8px 0 12px; }
    .hint { color: #9aabc3; font-size: 13px; }
    div.stButton > button, div.stDownloadButton > button {
        border-radius: 10px; border: 1px solid #2b9c7a; background: #14785f;
        color: white; font-weight: 600;
    }
    div.stButton > button:hover, div.stDownloadButton > button:hover {
        border-color: #43d6a5; background: #188b6d; color: white;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------- Helpers ----------
def read_csv_safely(path: Path):
    if not path.exists():
        return None
    try:
        return pd.read_csv(path, low_memory=False)
    except Exception as exc:
        st.error(f"Не удалось прочитать {path.name}: {exc}")
        return None


def run_analysis():
    script = next((p for p in SCRIPT_CANDIDATES if p.exists()), None)
    if script is None:
        st.error(
            "Не найден файл алгоритма. Ожидаются main_antifraud_updated.py, "
            "main.py или main (4).py."
        )
        return False

    missing = [p.name for p in [TRANSACTIONS_PATH] if not p.exists()]
    if missing:
        st.error("Не найдены исходные файлы: " + ", ".join(missing))
        return False

    with st.spinner("Алгоритм анализирует транзакции. Это может занять некоторое время..."):
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(BASE),
            capture_output=True,
            text=True,
        )
    if result.returncode != 0:
        st.error("Алгоритм завершился с ошибкой.")
        if result.stderr:
            st.code(result.stderr[-6000:])
        elif result.stdout:
            st.code(result.stdout[-6000:])
        return False

    st.success("Анализ завершён. Итоговые CSV-файлы обновлены.")
    if result.stdout:
        st.code(result.stdout[-3000:])
    return True


def money(value):
    try:
        return f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return "—"


def risk_color(level):
    text = str(level).lower()
    if "подозр" in text or "high" in text:
        return "🔴"
    if "прост" in text or "medium" in text:
        return "🟡"
    return "🟢"


# ---------- Sidebar ----------
with st.sidebar:
    st.markdown("## 🛡️ VERICAS ")
    st.caption("TRANSACTION INTELLIGENCE")
    page = st.radio(
        "Навигация",
        ["Обзор", "Транзакции", "Проверка риска", "Отчёты"],
        label_visibility="collapsed",
    )
    st.divider()
    st.markdown("**Состояние данных**")
    st.write("🟢 transactions.csv" if TRANSACTIONS_PATH.exists() else "⚪ transactions.csv отсутствует")
    st.write("🟢 clients.csv" if CLIENTS_PATH.exists() else "⚪ clients.csv отсутствует")
    st.write("🟢 merchants.csv" if MERCHANTS_PATH.exists() else "⚪ merchants.csv отсутствует")
    st.write("🟢 fraud_review.csv" if REVIEW_PATH.exists() else "⚪ fraud_review.csv отсутствует")
    st.write("🟢 team_antifraud_stage1.csv" if SUBMISSION_PATH.exists() else "⚪ submission CSV отсутствует")
    if st.button("▶ Запустить / обновить анализ", use_container_width=True):
        if run_analysis():
            st.rerun()
    st.caption("Результаты рассчитываются исходным Python-алгоритмом проекта.")

# ---------- Load data ----------
submission = read_csv_safely(SUBMISSION_PATH)
review = read_csv_safely(REVIEW_PATH)
transactions = read_csv_safely(TRANSACTIONS_PATH)

if submission is not None and "is_fraud" in submission.columns:
    submission["is_fraud"] = pd.to_numeric(submission["is_fraud"], errors="coerce").fillna(0).astype(int)
if review is not None:
    for col in ["risk_score", "amount"]:
        if col in review.columns:
            review[col] = pd.to_numeric(review[col], errors="coerce")
    if "timestamp" in review.columns:
        review["timestamp"] = pd.to_datetime(review["timestamp"], errors="coerce")

# Header
st.markdown(
    """
    <div class="hero">
      <div class="hero-kicker">SECURITY OPERATIONS CENTER</div>
      <div class="hero-title">AntiFraud Dashboard</div>
      <div class="hero-sub">Мониторинг транзакций · Анализ риска · Объяснимые результаты</div>
    </div>
    """,
    unsafe_allow_html=True,
)

if submission is None or review is None:
    st.warning(
        "Итоговые файлы пока не найдены. Проверь, что transactions.csv, merchants.csv "
        "и файл алгоритма находятся в одной папке с app.py, затем нажми "
        "«Запустить / обновить анализ» в боковой панели."
    )
    st.info("Ожидаемые результаты: team_antifraud_stage1.csv и fraud_review.csv.")
    st.stop()

if "is_fraud" not in submission.columns:
    st.error("В team_antifraud_stage1.csv нет столбца is_fraud.")
    st.stop()

total = len(transactions) if transactions is not None else len(submission)
flagged = int(submission["is_fraud"].sum())
safe = max(total - flagged, 0)
fraud_rate = (flagged / total * 100) if total else 0
risk_col = "risk_score" if "risk_score" in review.columns else None
high_risk = int((review[risk_col] >= 60).sum()) if risk_col else 0

# ---------- Overview ----------
if page == "Обзор":
    st.markdown('<div class="section-title">Ключевые показатели</div>', unsafe_allow_html=True)
    clients_data = read_csv_safely(CLIENTS_PATH)
    merchants_data = read_csv_safely(MERCHANTS_PATH)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Всего транзакций", f"{total:,}")
    c2.metric("Отмечено алгоритмом", f"{flagged:,}")
    c3.metric("Без отметки", f"{safe:,}")
    c4.metric("Клиентов", f"{len(clients_data):,}" if clients_data is not None else "—")
    c5.metric("Мерчантов", f"{len(merchants_data):,}" if merchants_data is not None else "—")

    left, right = st.columns([1.15, 1])
    with left:
        st.markdown('<div class="section-title">Распределение решений</div>', unsafe_allow_html=True)
        pie = pd.DataFrame({
            "Статус": ["Отмечено алгоритмом", "Без отметки"],
            "Количество": [flagged, safe],
        })
        fig = px.pie(
            pie, names="Статус", values="Количество", hole=0.68,
            color="Статус",
            color_discrete_map={"Отмечено алгоритмом": "#ef626c", "Без отметки": "#35c99a"},
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            font_color="#dce5f2", legend_title_text="", margin=dict(t=15, b=15, l=5, r=5),
        )
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.markdown('<div class="section-title">Уровни риска в review-файле</div>', unsafe_allow_html=True)
        if "risk_level" in review.columns:
            counts = review["risk_level"].fillna("Не указан").value_counts().rename_axis("Уровень").reset_index(name="Операций")
            fig = px.bar(counts, x="Операций", y="Уровень", orientation="h", text="Операций",
                         color="Уровень", color_discrete_sequence=["#ef626c", "#e8b84c", "#35c99a"])
            fig.update_layout(
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font_color="#dce5f2", showlegend=False, margin=dict(t=15, b=15, l=5, r=5),
                xaxis_title="", yaxis_title="",
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("В review-файле нет столбца risk_level.")

    st.markdown('<div class="section-title">Самые рискованные операции</div>', unsafe_allow_html=True)
    display_cols = [c for c in ["timestamp", "transaction_id", "client_id", "amount", "risk_score", "risk_level", "reasons"] if c in review.columns]
    if display_cols:
        st.dataframe(review.sort_values(risk_col, ascending=False).head(10)[display_cols] if risk_col else review[display_cols].head(10),
                     use_container_width=True, hide_index=True)
    st.caption("Важно: «отмечено алгоритмом» означает is_fraud = 1 по порогу risk_score ≥ 60 в исходном скрипте; это не подтверждённый факт мошенничества.")

# ---------- Transactions ----------
elif page == "Транзакции":
    st.markdown('<div class="section-title">Поиск и просмотр транзакций</div>', unsafe_allow_html=True)
    data = review.copy()
    if data.empty:
        st.info("В fraud_review.csv нет строк.")
    else:
        search = st.text_input("Поиск по transaction_id или client_id", placeholder="Введите идентификатор...")
        if search:
            mask = pd.Series(False, index=data.index)
            for col in ["transaction_id", "client_id", "merchant_id", "recipient_id"]:
                if col in data.columns:
                    mask |= data[col].astype(str).str.contains(search, case=False, na=False)
            data = data[mask]

        if "risk_level" in data.columns:
            levels = sorted(data["risk_level"].dropna().astype(str).unique().tolist())
            selected = st.multiselect("Уровень риска", levels, default=levels)
            data = data[data["risk_level"].astype(str).isin(selected)]

        if "status" in data.columns:
            statuses = sorted(data["status"].dropna().astype(str).unique().tolist())
            selected_status = st.multiselect("Статус операции", statuses, default=statuses)
            data = data[data["status"].astype(str).isin(selected_status)]

        st.caption(f"Показано операций из review-файла: {len(data):,}. Сам файл содержит не более 1000 записей.")
        st.dataframe(data, use_container_width=True, hide_index=True, height=520)
        st.download_button("⬇ Скачать текущую выборку CSV", data=data.to_csv(index=False).encode("utf-8-sig"),
                           file_name="filtered_transactions.csv", mime="text/csv")

# ---------- Risk review ----------
elif page == "Проверка риска":
    st.markdown('<div class="section-title">Анализ причин риска</div>', unsafe_allow_html=True)
    if review.empty:
        st.info("Нет операций для проверки.")
    else:
        if risk_col:
            min_score = int(review[risk_col].fillna(0).min())
            max_score = int(review[risk_col].fillna(0).max())
            threshold = st.slider("Минимальный risk score", min_value=min_score, max_value=max(max_score, min_score), value=min_score)
            candidates = review[review[risk_col].fillna(0) >= threshold].copy()
        else:
            candidates = review.copy()

        if "transaction_id" in candidates.columns:
            ids = candidates["transaction_id"].astype(str).tolist()
            chosen_id = st.selectbox("Выбери транзакцию", ids)
            row = candidates[candidates["transaction_id"].astype(str) == chosen_id].iloc[0]
            a, b, c = st.columns(3)
            a.metric("Risk score", money(row.get("risk_score")))
            b.metric("Сумма", money(row.get("amount")))
            c.metric("Уровень", str(row.get("risk_level", "—")))
            st.markdown("**Почему операция попала на проверку**")
            reasons = str(row.get("reasons", "")).strip()
            if reasons and reasons.lower() != "nan":
                for reason in reasons.split("; "):
                    st.warning(reason)
            else:
                st.info("В исходном файле причины не указаны.")
            st.markdown("**Данные операции**")
            st.json({k: (None if pd.isna(v) else str(v) if isinstance(v, pd.Timestamp) else v)
                     for k, v in row.to_dict().items()})
        else:
            st.dataframe(candidates, use_container_width=True, hide_index=True)

# ---------- Reports ----------
elif page == "Отчёты":
    st.markdown('<div class="section-title">Экспорт результатов</div>', unsafe_allow_html=True)
    st.write("Скачай файлы, созданные исходным алгоритмом.")
    if SUBMISSION_PATH.exists():
        st.download_button("⬇ Скачать team_antifraud_stage1.csv",
                           data=SUBMISSION_PATH.read_bytes(),
                           file_name="team_antifraud_stage1.csv", mime="text/csv",
                           use_container_width=True)
    if REVIEW_PATH.exists():
        st.download_button("⬇ Скачать fraud_review.csv",
                           data=REVIEW_PATH.read_bytes(),
                           file_name="fraud_review.csv", mime="text/csv",
                           use_container_width=True)
    st.divider()
    st.caption("team_antifraud_stage1.csv сохраняет исходный порядок transaction_id и содержит is_fraud. "
               "fraud_review.csv содержит до 1000 наиболее рискованных операций с объяснениями.")
