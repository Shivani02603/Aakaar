#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Registry Models
Defines contract types for API, DB, UI, Env, and AI contracts.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Any, List, Optional
from enum import Enum


class ContractType(Enum):
    API = "api"
    DATABASE = "database"
    UI = "ui"
    ENV = "env"
    AI = "ai"


@dataclass
class APIContract:
    """API Endpoint Contract"""

    contract_id: str
    endpoint: str = ""
    method: str = "GET"
    description: str = ""
    request_schema: Dict[str, Any] = field(default_factory=dict)
    response_schema: Dict[str, Any] = field(default_factory=dict)
    auth_required: bool = True
    auth_type: str = "bearer"
    req_ids: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    contract_type: str = "api"
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class DBContract:
    """Database Model Contract"""

    contract_id: str
    model_name: str = ""
    table_name: str = ""
    fields: List[Dict[str, Any]] = field(default_factory=list)
    indexes: List[Dict[str, Any]] = field(default_factory=list)
    relationships: List[Dict[str, Any]] = field(default_factory=list)
    req_ids: List[str] = field(default_factory=list)
    contract_type: str = "database"
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class UIContract:
    """UI Component Contract"""

    contract_id: str
    component_name: str = ""
    component_type: str = ""
    props: Dict[str, Any] = field(default_factory=dict)
    state_management: str = ""
    file_path: str = ""
    req_ids: List[str] = field(default_factory=list)
    contract_type: str = "ui"
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class EnvContract:
    """Environment Variable Contract"""

    contract_id: str
    var_name: str = ""
    var_type: str = "string"
    description: str = ""
    required: bool = False
    default_value: Optional[str] = None
    secret: bool = False
    contract_type: str = "env"
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class AIContract:
    """AI Model/Integration Contract"""

    contract_id: str
    model_name: str = ""
    provider: str = ""
    purpose: str = ""
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    req_ids: List[str] = field(default_factory=list)
    contract_type: str = "ai"
    created_at: datetime = field(default_factory=datetime.now)


def create_api_contract(
    contract_id: str,
    endpoint: str,
    method: str,
    description: str,
    request_schema: Dict[str, Any],
    response_schema: Dict[str, Any],
    auth_required: bool = True,
    auth_type: str = "bearer",
    req_ids: List[str] = None,
    tags: List[str] = None,
) -> APIContract:
    return APIContract(
        contract_id=contract_id,
        endpoint=endpoint,
        method=method,
        description=description,
        request_schema=request_schema,
        response_schema=response_schema,
        auth_required=auth_required,
        auth_type=auth_type,
        req_ids=req_ids or [],
        tags=tags or [],
    )


def create_db_contract(
    contract_id: str,
    model_name: str,
    table_name: str,
    fields: List[Dict[str, Any]],
    indexes: List[Dict[str, Any]] = None,
    relationships: List[Dict[str, Any]] = None,
    req_ids: List[str] = None,
) -> DBContract:
    return DBContract(
        contract_id=contract_id,
        model_name=model_name,
        table_name=table_name,
        fields=fields,
        indexes=indexes or [],
        relationships=relationships or [],
        req_ids=req_ids or [],
    )


def create_ui_contract(
    contract_id: str,
    component_name: str,
    component_type: str,
    props: Dict[str, Any],
    state_management: str,
    file_path: str,
    req_ids: List[str] = None,
) -> UIContract:
    return UIContract(
        contract_id=contract_id,
        component_name=component_name,
        component_type=component_type,
        props=props,
        state_management=state_management,
        file_path=file_path,
        req_ids=req_ids or [],
    )


def create_env_contract(
    contract_id: str,
    var_name: str,
    var_type: str,
    description: str,
    required: bool = False,
    default_value: Optional[str] = None,
    secret: bool = False,
) -> EnvContract:
    return EnvContract(
        contract_id=contract_id,
        var_name=var_name,
        var_type=var_type,
        description=description,
        required=required,
        default_value=default_value,
        secret=secret,
    )


def create_ai_contract(
    contract_id: str,
    model_name: str,
    provider: str,
    purpose: str,
    input_schema: Dict[str, Any],
    output_schema: Dict[str, Any],
    req_ids: List[str] = None,
) -> AIContract:
    return AIContract(
        contract_id=contract_id,
        model_name=model_name,
        provider=provider,
        purpose=purpose,
        input_schema=input_schema,
        output_schema=output_schema,
        req_ids=req_ids or [],
    )
