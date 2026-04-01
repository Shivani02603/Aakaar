#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Registry
Publishes and queries contracts for all artifacts.
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class Registry:
    """
    Central contract registry.
    Stores and retrieves API, DB, UI, Env, and AI contracts.
    """

    def __init__(self, storage_dir: str = "./.artifacts/registry"):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        self._contracts: Dict[str, Any] = {
            "api": {},
            "database": {},
            "ui": {},
            "env": {},
            "ai": {},
        }

        self._load_contracts()

    def _load_contracts(self) -> None:
        """Load contracts from storage"""
        for contract_type in self._contracts.keys():
            type_file = self.storage_dir / f"{contract_type}_contracts.json"
            if type_file.exists():
                try:
                    with open(type_file) as f:
                        self._contracts[contract_type] = json.load(f)
                except Exception as e:
                    logger.warning(f"Failed to load {contract_type} contracts: {e}")

    def _save_contracts(self, contract_type: str) -> None:
        """Save contracts to storage"""
        type_file = self.storage_dir / f"{contract_type}_contracts.json"
        with open(type_file, "w") as f:
            json.dump(self._contracts[contract_type], f, indent=2, default=str)

    def publish(self, contract: Any) -> str:
        """
        Publish a contract to the registry.

        Args:
            contract: APIContract, DBContract, UIContract, EnvContract, or AIContract

        Returns:
            contract_id
        """
        contract_type = contract.contract_type

        if contract_type not in self._contracts:
            self._contracts[contract_type] = {}

        contract_id = contract.contract_id

        self._contracts[contract_type][contract_id] = {
            "contract_id": contract_id,
            "contract_type": contract_type,
            "data": self._contract_to_dict(contract),
            "created_at": datetime.now().isoformat(),
        }

        self._save_contracts(contract_type)

        logger.info(f"Published {contract_type} contract: {contract_id}")
        return contract_id

    def _contract_to_dict(self, contract: Any) -> Dict[str, Any]:
        """Convert contract to dictionary"""
        result = {}
        for key in dir(contract):
            if key.startswith("_"):
                continue
            if key == "contract_type":
                continue
            value = getattr(contract, key, None)
            if callable(value):
                continue
            result[key] = value
        return result

    def query(
        self,
        contract_type: str,
        contract_id: Optional[str] = None,
        req_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Query contracts by type, ID, or requirement coverage.

        Args:
            contract_type: api, database, ui, env, or ai
            contract_id: Optional specific contract ID
            req_ids: Optional list of requirement IDs to filter by

        Returns:
            List of matching contracts
        """
        if contract_type not in self._contracts:
            return []

        contracts = list(self._contracts[contract_type].values())

        if contract_id:
            contracts = [c for c in contracts if c.get("contract_id") == contract_id]

        if req_ids:
            filtered = []
            for c in contracts:
                data = c.get("data", {})
                contract_req_ids = data.get("req_ids", [])
                if any(rid in contract_req_ids for rid in req_ids):
                    filtered.append(c)
            contracts = filtered

        return contracts

    def get_relevant_for_task(
        self,
        task: Dict[str, Any],
        domain: str = "backend",
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Get all contracts relevant for a specific task.

        Args:
            task: Task dictionary with req_ids, domain, etc.

        Returns:
            Dictionary with contract types as keys and lists of contracts as values
        """
        req_ids = task.get("req_ids", [])

        result = {}

        if domain in ("backend", "database", "api"):
            result["api"] = self.query("api", req_ids=req_ids)
            result["database"] = self.query("database", req_ids=req_ids)

        if domain in ("frontend", "ui"):
            result["ui"] = self.query("ui", req_ids=req_ids)

        if domain == "env":
            result["env"] = self.query("env")

        if domain == "ai":
            result["ai"] = self.query("ai", req_ids=req_ids)

        result["env"] = self.query("env")

        return result

    def get_contract(
        self, contract_type: str, contract_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get a specific contract by ID"""
        return self._contracts.get(contract_type, {}).get(contract_id)

    def list_contracts(self, contract_type: str) -> List[str]:
        """List all contract IDs of a given type"""
        return list(self._contracts.get(contract_type, {}).keys())

    def delete(self, contract_type: str, contract_id: str) -> bool:
        """Delete a contract"""
        if (
            contract_type in self._contracts
            and contract_id in self._contracts[contract_type]
        ):
            del self._contracts[contract_type][contract_id]
            self._save_contracts(contract_type)
            return True
        return False

    def clear(self, contract_type: Optional[str] = None) -> None:
        """Clear all contracts or contracts of a specific type"""
        if contract_type:
            self._contracts[contract_type] = {}
            self._save_contracts(contract_type)
        else:
            for ct in self._contracts:
                self._contracts[ct] = {}
                self._save_contracts(ct)

    def export_for_task(self, task: Dict[str, Any]) -> str:
        """
        Export contracts formatted for LLM context.

        Returns:
            Formatted string of contracts
        """
        contracts = self.get_relevant_for_task(task, task.get("domain", "backend"))

        output = []

        for contract_type, items in contracts.items():
            if not items:
                continue

            output.append(f"\n=== {contract_type.upper()} CONTRACTS ===\n")

            for item in items:
                data = item.get("data", {})

                if contract_type == "api":
                    output.append(
                        f"Endpoint: {data.get('method')} {data.get('endpoint')}"
                    )
                    output.append(f"  Description: {data.get('description')}")
                    output.append(
                        f"  Auth: {data.get('auth_required')} ({data.get('auth_type')})"
                    )
                    output.append(f"  Covers: {', '.join(data.get('req_ids', []))}\n")

                elif contract_type == "database":
                    output.append(
                        f"Model: {data.get('model_name')} ({data.get('table_name')})"
                    )
                    output.append(
                        f"  Fields: {', '.join(f['name'] for f in data.get('fields', []))}"
                    )
                    output.append(f"  Covers: {', '.join(data.get('req_ids', []))}\n")

                elif contract_type == "ui":
                    output.append(f"Component: {data.get('component_name')}")
                    output.append(f"  Type: {data.get('component_type')}")
                    output.append(f"  File: {data.get('file_path')}")
                    output.append(f"  Covers: {', '.join(data.get('req_ids', []))}\n")

                elif contract_type == "env":
                    output.append(f"Env: {data.get('var_name')}")
                    output.append(
                        f"  Type: {data.get('var_type')}, Required: {data.get('required')}"
                    )
                    output.append(f"  Secret: {data.get('secret')}\n")

                elif contract_type == "ai":
                    output.append(f"AI Model: {data.get('model_name')}")
                    output.append(f"  Provider: {data.get('provider')}")
                    output.append(f"  Purpose: {data.get('purpose')}")
                    output.append(f"  Covers: {', '.join(data.get('req_ids', []))}\n")

        return "\n".join(output)


registry = Registry()
