import sys
import os
sys.path.append(os.path.join(os.getcwd(), 'core', 'src'))
try:
    from backend_orchestrator.main import app
    print("SUCCESS: App imported")
except Exception as e:
    import traceback
    traceback.print_exc()
    sys.exit(1)
