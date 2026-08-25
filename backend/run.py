"""启动入口：uvicorn 单 worker（SSE 与进程内 BM25 索引要求单进程）。

用法：python run.py
"""
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        workers=1,
        reload=False,
        log_level="info",
    )
