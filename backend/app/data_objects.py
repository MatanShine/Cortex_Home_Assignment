from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List

import pandas as pd


logger = logging.getLogger(__name__)


@dataclass
class DataObject:
    """
    Wraps a pandas DataFrame and tracks manipulation history.
    LLMs receive only the manipulation history, not the raw data.
    """

    _data: pd.DataFrame
    manipulations: List[str] = field(default_factory=list)
    object_id: str = field(default_factory=lambda: f"data_{id(object())}")

    @property
    def is_empty(self) -> bool:
        return len(self._data) == 0

    @property
    def record_count(self) -> int:
        return len(self._data)

    def get_available_operations(self) -> List[str]:
        """Return list of available operations for this DataObject."""
        return ["filter_by", "calculate_pnl", "calculate_cost", "get_summary"]

    def get_available_columns(self) -> List[str]:
        """Return list of available columns in this DataObject."""
        return sorted(self._data.columns.tolist())

    def get_state_description(self) -> str:
        """Generate a description of current state for LLM."""
        desc = f"DataObject {self.object_id}:\n"
        desc += f"- Records: {self.record_count}\n"
        if self.manipulations:
            desc += "- Manipulations applied:\n"
            for i, manip in enumerate(self.manipulations, 1):
                desc += f"  {i}. {manip}\n"
        else:
            desc += "- No manipulations yet (raw data)\n"
        desc += f"- Available columns: {', '.join(self.get_available_columns())}\n"
        desc += f"- Available operations: {', '.join(self.get_available_operations())}\n"
        return desc

    def filter_by(self, column: str, value: Any) -> "DataObject":
        """Filter data by column matching value (case-insensitive for strings)."""
        logger.info(f"[DataObject {self.object_id}] Filtering by {column}={value}")

        # Validate column exists
        if column not in self._data.columns:
            available_cols = ", ".join(self.get_available_columns())
            error_msg = f"Column '{column}' not found. Available columns: {available_cols}"
            logger.error(f"[DataObject {self.object_id}] {error_msg}")
            raise ValueError(error_msg)

        # Perform case-insensitive filtering for string values
        if isinstance(value, str):
            # Case-insensitive comparison for string columns
            filtered_data = self._data[
                self._data[column].astype(str).str.lower() == value.lower()
            ].copy()
        else:
            # Exact match for non-string values
            filtered_data = self._data[self._data[column] == value].copy()
        
        new_obj = DataObject(
            _data=filtered_data,
            manipulations=self.manipulations + [f"filtered by {column}='{value}'"],
            object_id=self.object_id,
        )
        logger.info(
            f"[DataObject {self.object_id}] After filter: {len(filtered_data)} records"
        )
        return new_obj

    def filter_by_year(self, year: str) -> "DataObject":
        """Filter by year (convenience method)."""
        return self.filter_by("year", str(year))

    def filter_by_timeframe(self, timeframe: Dict[str, Any]) -> "DataObject":
        """Filter by timeframe dict (year, quarter, month)."""
        logger.info(f"[DataObject {self.object_id}] Filtering by timeframe: {timeframe}")
        filtered_data = self._data.copy()
        manip_desc = []

        if timeframe.get("year"):
            filtered_data = filtered_data[
                filtered_data["year"] == str(timeframe["year"])
            ]
            manip_desc.append(f"year={timeframe['year']}")

        if timeframe.get("quarter"):
            quarter_str = f"{timeframe['year']}-Q{timeframe['quarter']}"
            filtered_data = filtered_data[filtered_data["quarter"] == quarter_str]
            manip_desc.append(f"Q{timeframe['quarter']}")

        if timeframe.get("month"):
            month_str = f"{timeframe['year']}-M{timeframe['month']:02d}"
            filtered_data = filtered_data[filtered_data["month"] == month_str]
            manip_desc.append(f"M{timeframe['month']:02d}")

        new_obj = DataObject(
            _data=filtered_data,
            manipulations=self.manipulations
            + [f"filtered by timeframe: {', '.join(manip_desc)}"],
            object_id=self.object_id,
        )
        logger.info(
            f"[DataObject {self.object_id}] After timeframe filter: {len(filtered_data)} records"
        )
        return new_obj

    def calculate_pnl(self) -> Dict[str, Any]:
        """Calculate P&L summary and update manipulation history."""
        logger.info(f"[DataObject {self.object_id}] Calculating P&L")

        if self.is_empty:
            return {"error": "No data to calculate P&L", "total_profit": 0}

        total_profit = self._data["profit"].sum()
        income = self._data[self._data["profit"] > 0]["profit"].sum()
        expenses = self._data[self._data["profit"] < 0]["profit"].sum()

        # Breakdown by entity
        by_entity = (
            self._data.groupby("entity_name")["profit"]
            .sum()
            .sort_values(ascending=False)
            .to_dict()
        )

        # Breakdown by property
        by_property = (
            self._data.groupby("property_name")["profit"]
            .sum()
            .sort_values(ascending=False)
            .to_dict()
        )

        result = {
            "total_profit": float(total_profit),
            "income": float(income),
            "expenses": float(expenses),
            "by_entity": {k: float(v) for k, v in by_entity.items()},
            "by_property": {k: float(v) for k, v in by_property.items()},
            "record_count": self.record_count,
        }

        self.manipulations.append(
            f"calculated P&L: total_profit=${total_profit:,.2f}"
        )
        logger.info(
            f"[DataObject {self.object_id}] P&L calculated: ${total_profit:,.2f}"
        )
        return result

    def calculate_cost(self) -> Dict[str, Any]:
        """Calculate cost breakdown and update manipulation history."""
        logger.info(f"[DataObject {self.object_id}] Calculating costs")

        # Only expenses (negative profit)
        expense_data = self._data[self._data["profit"] < 0]

        if expense_data.empty:
            return {"error": "No expense data found", "total_cost": 0}

        total_cost = expense_data["profit"].sum()

        # By category
        by_category = (
            expense_data.groupby("ledger_category")["profit"].sum().sort_values().to_dict()
        )

        # By group
        by_group = (
            expense_data.groupby("ledger_group")["profit"].sum().sort_values().to_dict()
        )

        result = {
            "total_cost": float(total_cost),
            "by_category": {k: float(v) for k, v in by_category.items()},
            "by_group": {k: float(v) for k, v in by_group.items()},
            "record_count": len(expense_data),
        }

        self.manipulations.append(
            f"calculated costs: total_cost=${total_cost:,.2f}"
        )
        logger.info(
            f"[DataObject {self.object_id}] Costs calculated: ${total_cost:,.2f}"
        )
        return result

    def get_summary(self) -> Dict[str, Any]:
        """Get summary statistics."""
        logger.info(f"[DataObject {self.object_id}] Getting summary")

        if self.is_empty:
            return {"error": "No data", "record_count": 0}

        summary = {
            "record_count": self.record_count,
            "unique_entities": self._data["entity_name"].nunique(),
            "unique_properties": self._data["property_name"].nunique(),
            "years": sorted(self._data["year"].unique().tolist()),
            "total_profit": float(self._data["profit"].sum()),
        }

        self.manipulations.append("retrieved summary statistics")
        return summary


