import json
import re
import urllib.error
import urllib.request

src = open(r"C:\Users\cyycy\Desktop\day01.py", encoding="utf-8").read()
key = re.search(r'key\s*=\s*"([^"]+)"', src).group(1)

print("key 长度:", len(key))
print("含空白字符:", any(c.isspace() for c in key))
print("含引号:", '"' in key or "'" in key)
print("形如 id.secret:", "." in key)
print("首尾:", key[:4] + " ... " + key[-4:])

body = {"model": "glm-4.7-flash", "messages": [{"role": "user", "content": "Say hi"}]}
req = urllib.request.Request(
    "https://open.bigmodel.cn/api/paas/v4/chat/completions",
    data=json.dumps(body).encode("utf-8"),
    headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
)
try:
    res = json.load(urllib.request.urlopen(req, timeout=20))
    print("成功:", res["choices"][0]["message"]["content"])
except urllib.error.HTTPError as e:
    print("HTTP", e.code)
    print("响应体:", e.read().decode("utf-8", errors="replace"))
except Exception as e:
    print("其他错误:", type(e).__name__, str(e))
