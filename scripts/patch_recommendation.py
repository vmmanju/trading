from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
file_path = _project_root / "services" / "recommendation.py"

content = file_path.read_text()

old_code = """    # 1. Normalize symbol aggressively
    symbol = symbol.strip().upper()
    if not symbol.endswith(".NS") and "." not in symbol:
        symbol += ".NS\""""

# Wait, the above has a quote at the end in my thought? No.
# Let's use a simpler search.

target = 'if not symbol.endswith(".NS") and "." not in symbol:\n        symbol += ".NS"'
if target in content:
    print("Found target!")
    new_content = content.replace(target, "# Symbol already normalized by Assistant")
    file_path.write_text(new_content)
    print("Patched successfully!")
else:
    print("Target NOT found!")
    # Try with different line endings
    target_crlf = target.replace("\n", "\r\n")
    if target_crlf in content:
        print("Found target (CRLF)!")
        new_content = content.replace(target_crlf, "# Symbol already normalized by Assistant")
        file_path.write_text(new_content)
        print("Patched successfully (CRLF)!")
    else:
        print("Target STILL NOT found!")
