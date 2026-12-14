from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import SGDOneClassSVM
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler

BASE = Path(__file__).resolve().parent
TX_PATH = BASE / "transactions.csv"
CLIENTS_PATH = BASE / "clients.csv"
MERCHANTS_PATH = BASE / "merchants.csv"
OUT_PATH = BASE / "team_antifraud_stage1.csv"
DETAILS_PATH = BASE / "fraud_review.csv"
ALL_RESULTS_PATH = BASE / "all_transaction_results.csv"


def add_reason(df, mask, points, text):
    df.loc[mask, "risk_score"] += points
    df.loc[mask, "reasons"] = df.loc[mask, "reasons"].apply(
        lambda old: f"{old}; {text}" if old else text
    )


def main():
    tx = pd.read_csv(
        TX_PATH,
        parse_dates=["timestamp"],
        dtype={"transaction_id": "string", "client_id": "string",
               "merchant_id": "string", "recipient_id": "string"}
    )
    required = {"timestamp", "transaction_id", "client_id", "amount",
                "status", "type", "merchant_id", "recipient_id"}
    missing = required - set(tx.columns)
    if missing:
        raise ValueError("В transactions.csv отсутствуют колонки: " + ", ".join(sorted(missing)))

    tx = tx.sort_values(["client_id", "timestamp"]).reset_index(drop=True)
    tx["amount"] = pd.to_numeric(tx["amount"], errors="coerce").fillna(0)
    tx["risk_score"] = 0
    tx["reasons"] = ""

    # Personal baseline: median is less sensitive to occasional large purchases.
    client_stats = tx.groupby("client_id")["amount"].agg(
        client_median="median", client_count="size"
    )
    tx = tx.join(client_stats, on="client_id")
    tx["amount_ratio"] = tx["amount"] / tx["client_median"].clip(lower=1000)

    # Client profile: registration date helps identify unusually new accounts.
    if CLIENTS_PATH.exists():
        clients = pd.read_csv(
            CLIENTS_PATH,
            parse_dates=["registration_date"],
            dtype={"client_id": "string"}
        )
        clients = clients.drop_duplicates("client_id", keep="last")
        client_dates = clients.set_index("client_id")["registration_date"]
        tx["client_registration"] = tx["client_id"].map(client_dates)
        tx["client_age_days"] = (
            tx["timestamp"] - tx["client_registration"]
        ).dt.total_seconds().div(86400)
    else:
        tx["client_registration"] = pd.NaT
        tx["client_age_days"] = np.nan

    # Global thresholds keep the code reusable on stage 2.
    q95 = tx["amount"].quantile(0.95)
    q99 = tx["amount"].quantile(0.99)
    q995 = tx["amount"].quantile(0.995)

    hour = tx["timestamp"].dt.hour
    add_reason(tx, (hour < 5) & (tx["amount"] >= q95), 25, "крупная ночная операция")
    add_reason(tx, tx["amount"] >= q99, 20, "сумма входит в верхний 1%")
    add_reason(tx, (tx["amount_ratio"] >= 8) & (tx["amount"] >= q95), 30,
               "резкий скачок относительно обычных сумм клиента")
    add_reason(tx, tx["amount"] >= q995, 15, "особо крупная сумма")

    # A newly registered client gets an additional signal only on a large payment.
    new_client_large = tx["client_age_days"].between(0, 7) & (tx["amount"] >= q95)
    add_reason(tx, new_client_large, 25,
               "крупная операция от недавно зарегистрированного клиента")

    # First-time destination for this client.
    tx["destination"] = np.where(
        tx["type"].eq("p2p"), "C:" + tx["recipient_id"].fillna(""),
        "M:" + tx["merchant_id"].fillna("")
    )
    tx["destination_seen_before"] = tx.groupby(
        ["client_id", "destination"]
    ).cumcount()
    new_large = (tx["destination_seen_before"] == 0) & (tx["amount"] >= q95)
    add_reason(tx, new_large, 20, "первая крупная операция этому получателю")

    # Burst activity: many operations in a short period.
    tx["previous_time"] = tx.groupby("client_id")["timestamp"].shift()
    tx["minutes_from_previous"] = (
        tx["timestamp"] - tx["previous_time"]
    ).dt.total_seconds().div(60)
    rapid = tx["minutes_from_previous"].le(10)
    tx["rapid_chain"] = rapid.groupby(tx["client_id"]).transform(
        lambda s: s.rolling(4, min_periods=4).sum()
    )
    add_reason(tx, tx["rapid_chain"].ge(3), 25, "серия быстрых операций")

    # Repeated transfers/payments to the same destination within one hour.
    tx["destination_gap_min"] = tx.groupby(
        ["client_id", "destination"]
    )["timestamp"].diff().dt.total_seconds().div(60)
    repeated_destination = tx["destination_gap_min"].le(60)
    add_reason(tx, repeated_destination & (tx["amount"] >= q95), 20,
               "повторная крупная операция тому же получателю")

    # A failed high-value attempt followed quickly by a successful transaction.
    tx["previous_status"] = tx.groupby("client_id")["status"].shift()
    tx["previous_amount"] = tx.groupby("client_id")["amount"].shift()
    failed_then_success = (
        tx["previous_status"].eq("failed")
        & tx["status"].eq("success")
        & tx["minutes_from_previous"].le(30)
        & (tx["previous_amount"] >= q99)
    )
    add_reason(tx, failed_then_success, 40,
               "успешная операция вскоре после крупного отказа")

    # A very large failed attempt is still useful for analyst review.
    add_reason(tx, tx["status"].eq("failed") & (tx["amount"] >= q995), 30,
               "отклонённая операция на аномально крупную сумму")

    # Recently registered merchants add risk only together with a sizable payment.
    if MERCHANTS_PATH.exists():
        merchants = pd.read_csv(MERCHANTS_PATH, parse_dates=["registration_date"])
        merchants = merchants.drop_duplicates("merchant_id", keep="last")
        merchant_dates = merchants.set_index("merchant_id")["registration_date"]
        tx["merchant_registration"] = tx["merchant_id"].map(merchant_dates)
        if "merchant_category" in merchants.columns:
            merchant_categories = merchants.set_index("merchant_id")["merchant_category"]
            tx["merchant_category"] = tx["merchant_id"].map(merchant_categories)
        else:
            tx["merchant_category"] = np.nan
        tx["merchant_age_days"] = (
            tx["timestamp"] - tx["merchant_registration"]
        ).dt.total_seconds().div(86400)
        new_merchant = tx["merchant_age_days"].between(0, 30) & (tx["amount"] >= q95)
        add_reason(tx, new_merchant, 20, "крупный платёж недавно зарегистрированному магазину")
    else:
        tx["merchant_registration"] = pd.NaT
        tx["merchant_category"] = np.nan
        tx["merchant_age_days"] = np.nan

    # =====================================================
    # STAGE 2 MACHINE LEARNING
    # =====================================================
    ml_features = pd.DataFrame(index=tx.index)
    ml_features["amount"] = tx["amount"].fillna(0)
    ml_features["hour"] = tx["timestamp"].dt.hour.fillna(0)
    ml_features["amount_ratio"] = tx["amount_ratio"].fillna(1)
    ml_features["client_age_days"] = tx["client_age_days"].fillna(365)
    ml_features["rapid_chain"] = tx["rapid_chain"].fillna(0)
    ml_features["merchant_age_days"] = tx["merchant_age_days"].fillna(365)
    ml_features["is_failed"] = tx["status"].eq("failed").astype(int)
    ml_features["is_p2p"] = tx["type"].eq("p2p").astype(int)

    scaled_features = RobustScaler().fit_transform(ml_features)

    iso_model = IsolationForest(
        n_estimators=200,
        contamination=0.01,
        random_state=42,
        n_jobs=-1,
    )
    tx["ml_isolation_forest"] = (
        iso_model.fit_predict(scaled_features) == -1
    ).astype(int)

    lof_model = LocalOutlierFactor(
        n_neighbors=35,
        contamination=0.01,
        n_jobs=-1,
    )
    tx["ml_lof"] = (lof_model.fit_predict(scaled_features) == -1).astype(int)

    svm_model = SGDOneClassSVM(
        nu=0.01,
        random_state=42,
    )
    tx["ml_sgd_svm"] = (
        svm_model.fit_predict(scaled_features) == -1
    ).astype(int)

    ml_columns = ["ml_isolation_forest", "ml_lof", "ml_sgd_svm"]
    tx["ml_model_count"] = tx[ml_columns].sum(axis=1)
    tx["ml_anomaly"] = tx["ml_model_count"].ge(2).astype(int)
    add_reason(
        tx,
        tx["ml_anomaly"].eq(1),
        35,
        "несколько ML-моделей обнаружили аномальное поведение",
    )

    tx["combined_score"] = tx["risk_score"]
    tx["risk_level"] = np.select(
        [
            tx["combined_score"] >= 80,
            tx["combined_score"] >= 40,
        ],
        [
            "Подозрительный",
            "Простой",
        ],
        default="Лёгкий",
    )
    tx["is_fraud"] = (tx["combined_score"] >= 60).astype(int)

    # Submission must preserve the original transaction order.
    original = pd.read_csv(TX_PATH, usecols=["transaction_id"])
    submission = original.merge(
        tx[["transaction_id", "is_fraud"]], on="transaction_id", how="left"
    )
    submission["is_fraud"] = submission["is_fraud"].fillna(0).astype(int)
    submission.to_csv(OUT_PATH, index=False)

    review_cols = [
        "timestamp", "transaction_id", "client_id", "type", "amount", "status",
        "merchant_id", "merchant_category", "recipient_id",
        "client_registration", "client_age_days",
        "merchant_registration", "merchant_age_days",
        "risk_score", "risk_level", "reasons","combined_score",
        "ml_anomaly", "ml_model_count",
        "ml_isolation_forest", "ml_lof", "ml_sgd_svm"
    ]
    tx.sort_values(["risk_score", "amount"], ascending=False)[review_cols].head(1000).to_csv(
        DETAILS_PATH, index=False
    )

    all_result_cols = [
        "timestamp", "transaction_id", "client_id", "type", "amount", "status",
        "merchant_id", "merchant_category", "recipient_id",
        "client_registration", "client_age_days",
        "merchant_registration", "merchant_age_days",
        "risk_score", "combined_score", "risk_level", "is_fraud", "reasons",
        "amount_ratio", "rapid_chain", "minutes_from_previous",
        "ml_anomaly", "ml_model_count",
        "ml_isolation_forest", "ml_lof", "ml_sgd_svm",
    ]
    tx.sort_values(
        ["combined_score", "amount"], ascending=False
    )[all_result_cols].to_csv(ALL_RESULTS_PATH, index=False)

    print(f"Операций обработано: {len(tx):,}")
    print(f"Подозрительных: {tx['is_fraud'].sum():,} ({tx['is_fraud'].mean():.2%})")
    print(f"Файл для сдачи: {OUT_PATH.name}")
    print(f"Файл для проверки: {DETAILS_PATH.name}")
    print(f"Все операции с оценками: {ALL_RESULTS_PATH.name}")


if __name__ == "__main__":
    main()
