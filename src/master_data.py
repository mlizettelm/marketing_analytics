"""Command-line entry point: python -m src.master_data."""
from .dimensions import load_config, build_dimensions, build_executions, export_master_data
from .validation import validate_config, validate_master_data


def run():
    config = load_config()
    budget = validate_config(config)
    dims = build_dimensions(config)
    execution = build_executions(config, dims)
    report = validate_master_data(config, dims, execution)
    export_master_data(dims, execution)
    for name, frame in dims.items():
        print(f"{name}: {len(frame):,} rows")
    print(f"2023 spend: ${sum(budget.historical_spend):,.2f}")
    print(f"2024 planned: ${sum(budget.planned_budget):,.2f}")
    print(report)
    return dims, execution, budget, report


if __name__ == "__main__":
    run()
