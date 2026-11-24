#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Storage stores: where the server keeps uploaded files.

Choose one per upload with store_id= (client.datasets.add_file, client.files.replace)
or by default per project or instrument with update_settings(default_store_id=...).
"""

from typing import Dict, List

from .base import BaseResource
from ..models import Store


class StorageOperations(BaseResource):
    """Operations on the server's storage configuration.

    Access via: client.storage.*
    """

    def stores(self) -> List[Dict]:
        """List the stores this server can keep files in.

        Returns:
            List[Dict]: Store records with id, display_name, description, and
                default (True for the store uploads use when nothing else
                names one).
        """
        return [Store.model_validate(s).model_dump() for s in self._request('get', '/storage/stores')]
