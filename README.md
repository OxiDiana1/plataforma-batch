# Plataforma Batch (Flask + Redis + Kubernetes)

Sistema de procesamiento por lotes distribuido y tolerante a fallos con **Flask**, **Redis** y **Kubernetes**. Compara ejecución secuencial frente a ejecución distribuida Master-Worker con medición de consolidado, tiempos, escalabilidad y recuperación ante fallos.

> **Descripción corta para GitHub:**  
> Plataforma batch con Master Flask, Redis y N Workers en Kubernetes. Chunking de 50, toma atómica (`BRPOPLPUSH`), idempotencia (`HSETNX`), Janitor de recuperación, benchmarks P=1 vs P=4 y prueba de caída de Pod en vivo.

---

## Preparación previa (VS Code + PowerShell)

Abre VS Code en `C:\Users\Oxi_diana1\Desktop\plataforma-batch` y confirma **Docker Desktop encendido** + **Kubernetes activo**. Prepara **3 terminales** (`+` en el panel de terminal):

- **Terminal 1:** `kubectl port-forward` al Master.
- **Terminal 2:** limpieza, despliegue, peticiones (`Invoke-RestMethod`) y escalado.
- **Terminal 3:** borrar Pods en vivo para probar tolerancia a fallos.

---

## FASE 0: Limpiar todo para demostrar desde cero (~1 min)

En **Terminal 2** (dentro de `plataforma-batch`):

```powershell
kubectl delete -f k8s.yaml --ignore-not-found=true
kubectl get all
```

*(Opcional)* Verificar imágenes locales (`master-batch` y `worker-batch`, ~49 MB):

```powershell
docker images | Select-String "batch"
```

---

## FASE 1: Arquitectura y puntos clave del código (1–2 min)

En `app.py`:
1. **3 modos:** `modo_secuencial`, `modo_master`, `modo_worker`.
2. **Chunking de 50:** `TAMANO_CHUNK = 50` en `modo_master` (evita 10,000 viajes a Redis).
3. **Toma atómica:** `r.brpoplpush(...)` en `modo_worker`.
4. **Idempotencia:** `r.hsetnx(...)` para evitar duplicados.
5. **Janitor:** `elif time.time() - sin_cambio > 5` para reencolar bloques si un Worker muere.

En `k8s.yaml`: **6 recursos separados por `---`** (`ConfigMap` con `REDIS_HOST=redis`, `Deployments` y `Services` de Redis, Master y Worker, con límites de CPU/RAM y DNS interno `redis` / `master`).

---

## FASE 2: Despliegue desde cero en Kubernetes (1–2 min)

En **Terminal 2**:

```powershell
kubectl apply -f k8s.yaml
```

Salida esperada:

```text
configmap/app-config created
deployment.apps/redis created
service/redis created
deployment.apps/master created
service/master created
deployment.apps/worker created
```

Espera 15 s y verifica (`redis-...`, `master-...`, `worker-...` en `Running`):

```powershell
kubectl get pods
```

---

## FASE 3: Abrir el túnel al Master (Terminal 1)

En **Terminal 1** (no cerrar):

```powershell
kubectl port-forward svc/master 5000:5000
```

Salida esperada:

```text
Forwarding from 127.0.0.1:5000 -> 5000
```

---

## FASE 4: Corrida comparativa P = 1 vs P = 4 (3–4 min)

### 4.1 Prueba con P = 1 (1 réplica)

En **Terminal 2**:

```powershell
kubectl get pods -l app=worker
Invoke-RestMethod -Method Post -Uri http://localhost:5000/procesar -ContentType "application/json" -Body '{"n":10000}'
```

Referencia (~35 s):

```text
consolidado      n tiempo_seg
-----------      - ----------
 2374820098  10000    35,1775
```

*(Opcional)* Comparar con secuencial: `python app.py secuencial 10000`.

### 4.2 Escalar a P = 4 réplicas

En **Terminal 2**:

```powershell
kubectl scale deployment worker --replicas=4
kubectl get pods -l app=worker
Invoke-RestMethod -Method Post -Uri http://localhost:5000/procesar -ContentType "application/json" -Body '{"n":10000}'
```

Referencia (~16 s):

```text
consolidado      n tiempo_seg
-----------      - ----------
 2374820098  10000    16,0024
```

Mismo consolidado (`2,374,820,098`); Speedup **2.20×**, eficiencia **55%** (consolidación centralizada en Master y límite de `500m` CPU por Pod; en informe: `P=2` ≈ `24.08 s`).

---

## FASE 5: Prueba de tolerancia a fallos en vivo (2 min)

En **Terminal 2**, lanza un lote de `30,000`:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:5000/procesar -ContentType "application/json" -Body '{"n":30000}'
```

De inmediato, en **Terminal 3**, elimina un Worker en ejecución (o usa `kubectl get pods -l app=worker` y `kubectl delete pod <NOMBRE>`):

```powershell
kubectl delete pod -l app=worker --field-selector=status.phase=Running
```

Al terminar (~69 s) en **Terminal 2**:

```text
consolidado      n tiempo_seg
-----------      - ----------
 7124944431  30000    69,6571
```

Verifica que Kubernetes repuso el Worker en **Terminal 3**:

```powershell
kubectl get pods -l app=worker
```

Consolidado idéntico al secuencial (`python app.py secuencial 30000` da `7,124,944,431` en ~49.62 s): cero pérdida y cero duplicados.

---

## FASE 6: Conclusiones (1 min)

- **Correctitud y confiabilidad:** `BRPOPLPUSH`, `HSETNX` y el Janitor garantizan cero pérdidas ni duplicados ante caídas de Pods.
- **Rendimiento:** el chunking de 50 redujo el overhead de Redis (de ~52 s a ~35 s con `P=1`).
- **Escalabilidad:** Speedup sublineal (**2.20×** con `P=4`) por cuello de botella del Master y límites de CPU.
- **Trabajo futuro:** Redis sigue siendo SPOF; mitigar con **Redis Sentinel** y particionado directo.
