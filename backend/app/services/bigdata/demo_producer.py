"""Demo Kafka producer: realistic lab chemistry events for local streaming tests.

Usage (from backend/ with venv active and Kafka running):

    python -m app.services.bigdata.demo_producer --rate 20 --seconds 60
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone


def main() -> None:
    parser = argparse.ArgumentParser(description="LabAssist Big Data Kafka demo producer")
    parser.add_argument("--brokers", default="127.0.0.1:9092")
    parser.add_argument("--topic", default="labassist.lab.events")
    parser.add_argument("--rate", type=float, default=10.0, help="events per second")
    parser.add_argument("--seconds", type=float, default=30.0)
    args = parser.parse_args()

    try:
        from kafka import KafkaProducer
    except ImportError as exc:
        raise SystemExit("Install kafka-python: pip install -r requirements-bigdata.txt") from exc

    producer = KafkaProducer(
        bootstrap_servers=args.brokers.split(","),
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
    )
    analytes = ["glucose_mmol_l", "creatinine_umol_l", "sodium_mmol_l", "potassium_mmol_l"]
    interval = 1.0 / max(0.1, args.rate)
    end = time.time() + args.seconds
    sent = 0
    print(f"Producing to {args.topic} @ {args.rate} eps for {args.seconds}s …")
    while time.time() < end:
        analyte = random.choice(analytes)
        base = {
            "glucose_mmol_l": random.gauss(5.5, 1.2),
            "creatinine_umol_l": random.gauss(80, 15),
            "sodium_mmol_l": random.gauss(140, 3),
            "potassium_mmol_l": random.gauss(4.2, 0.4),
        }[analyte]
        # Occasional anomalies
        if random.random() < 0.05:
            base *= random.choice([0.2, 3.5])
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sample_id": f"S{random.randint(10000, 99999)}",
            "analyte": analyte,
            "value": round(base, 3),
            "unit": analyte.split("_")[-1],
            "instrument": random.choice(["Cobas-8000", "Architect-ci8200", "AU5800"]),
        }
        producer.send(args.topic, event)
        sent += 1
        time.sleep(interval)
    producer.flush()
    producer.close()
    print(f"Sent {sent} events.")


if __name__ == "__main__":
    main()
