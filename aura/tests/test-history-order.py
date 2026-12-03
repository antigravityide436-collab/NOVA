#!/usr/bin/env python3
"""Regression: a limited conversation read must retain the newest messages."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class HistoryOrder(unittest.TestCase):
    def test_recent_history(self):
        with tempfile.TemporaryDirectory(prefix='aura-history-test-') as temp:
            # Persistence imports initialise global paths; keep those inside temp too.
            os.environ['AURA_DATA_DIR'] = temp
            os.environ['AURA_DB_PATH'] = str(Path(temp) / 'test.db')
            from persistence.db import DatabaseManager
            from persistence.repositories.memory_repo import MemoryRepository
            db = DatabaseManager(Path(temp) / 'history.db')
            db.initialize()
            repo = MemoryRepository(db)
            for i in range(165):
                repo.add_message('user', f'message-{i:03d}', session_id='test')
            for session in ('test', None):
                msgs = repo.get_messages(session_id=session, limit=160)
                self.assertEqual(len(msgs), 160)
                self.assertEqual(msgs[0]['content'], 'message-005')
                self.assertEqual(msgs[-1]['content'], 'message-164')
            db.close_thread_connection()

if __name__ == '__main__':
    unittest.main()
