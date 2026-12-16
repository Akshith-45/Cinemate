# MongoDB Atlas Configuration Guide

CineMate uses **MongoDB Atlas** as its primary database, targeting the database named `cinemate_db`.

## 1. Create a Cluster

1. Sign in to [MongoDB Atlas](https://www.mongodb.com/atlas).
2. Create a new project (e.g., `CineMate`).
3. Deploy a cluster (the **M0 Free** tier is sufficient for development).

## 2. Create a Database User

1. Go to **Database Access** -> **Add New Database User**.
2. Choose **Password** authentication.
3. Grant **Read and write to any database** (or scope to `cinemate_db` in production).
4. Save the username and password securely. If your password contains special characters (`@`, `:`, `/`, `#`, `?`, `%`), URL-encode them in `MONGO_URI`.

## 3. Configure Network Access

1. Go to **Network Access** -> **Add IP Address**.
2. Click **Add Current IP Address** for local development (or restrict to server egress IPs in production).

## 4. Obtain the Connection String

1. Go to **Database** -> **Connect** -> **Drivers** -> **Python (3.12 or later)**.
2. Copy the SRV connection string:
   ```text
   mongodb+srv://<username>:<password>@<cluster-host>/?retryWrites=true&w=majority&appName=CineMate
   ```
3. Set `MONGO_URI` and `DATABASE_NAME=cinemate_db` in `backend/.env`.

## 5. Verify Connectivity

Start the backend (`python run.py`) and request:

```text
GET http://127.0.0.1:5000/api/health/database
```

A `200 OK` response with `"connected": true` and `"database": "cinemate_db"` confirms PyMongo can reach Atlas. Note that MongoDB Atlas creates the `cinemate_db` database automatically upon the first write operation in later stages.
