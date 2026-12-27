import os, sys, json, time, redis
from flask import Flask, request, jsonify

REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

def generar_lote(n):
    return [{"id": i} for i in range(n)]

def procesar_tarea(t):
    total = 0
    for i in range(5000):
        total += (t["id"] * i) % 97
    return {"id": t["id"], "resultado": total}

def modo_secuencial(n):
    lote = generar_lote(n)
    inicio = time.perf_counter()
    res = [procesar_tarea(t) for t in lote]
    fin = time.perf_counter()
    print(json.dumps({
        "n": n,
        "tiempo_seg": round(fin - inicio, 4),
        "consolidado": sum(r["resultado"] for r in res)
    }))

def modo_worker():
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    while True:
        chunk_json = r.brpoplpush("lista:tareas", "lista:procesando", timeout=5)
        if chunk_json is None:
            continue
        chunk = json.loads(chunk_json)
        resultados = []
        for t in chunk:
            if not r.hexists("hash:resultados", str(t["id"])):
                resultados.append(procesar_tarea(t))
        for res in resultados:
            r.hsetnx("hash:resultados", str(res["id"]), json.dumps(res))
        r.lrem("lista:procesando", 1, chunk_json)

def modo_master():
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    app = Flask(__name__)

    @app.route("/procesar", methods=["POST"])
    def procesar():
        n = int(request.json.get("n", 10000))
        r.delete("lista:tareas", "lista:procesando", "hash:resultados")
        lote = generar_lote(n)
        inicio = time.perf_counter()

        TAMANO_CHUNK = 50
        for i in range(0, n, TAMANO_CHUNK):
            chunk = lote[i:i + TAMANO_CHUNK]
            r.lpush("lista:tareas", json.dumps(chunk))

        ultimo = 0
        sin_cambio = time.time()
        while r.hlen("hash:resultados") < n:
            actual = r.hlen("hash:resultados")
            if actual != ultimo:
                ultimo = actual
                sin_cambio = time.time()
            elif time.time() - sin_cambio > 5 and r.llen("lista:tareas") == 0 and r.llen("lista:procesando") > 0:
                while r.llen("lista:procesando") > 0:
                    r.rpoplpush("lista:procesando", "lista:tareas")
                sin_cambio = time.time()
            time.sleep(0.1)

        fin = time.perf_counter()
        resultados = [json.loads(v) for v in r.hvals("hash:resultados")]
        return jsonify({
            "n": n,
            "tiempo_seg": round(fin - inicio, 4),
            "consolidado": sum(x["resultado"] for x in resultados)
        })

    app.run(host="0.0.0.0", port=5000)

if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "secuencial"
    if modo == "secuencial":
        modo_secuencial(int(sys.argv[2]) if len(sys.argv) > 2 else 10000)
    elif modo == "worker":
        modo_worker()
    elif modo == "master":
        modo_master()