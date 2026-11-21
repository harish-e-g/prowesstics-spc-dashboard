# SPC Production Dashboard — AutoPrecision Manufacturing Pvt. Ltd.

A real-time **Statistical Process Control (SPC) Dashboard** built for an automotive component manufacturing production floor. Simulates live quality data from CNC grinding machines and displays it in a Power BI–style interface.

---

## Live Demo Preview

![Dashboard Preview](https://img.shields.io/badge/Status-Live%20Demo-brightgreen)

**Live:** https://harish-e-g.github.io/prowesstics-spc-dashboard/

The live demo runs entirely in the browser: `public/demo-backend.js` simulates the machines and answers the same `/api` calls as `server.py`. To run with the Python server and SQLite instead, open `http://localhost:3001` after `python3 server.py`.

---

## What It Does

- **Real-time monitoring** of 3 grinding machines (GRD-01, GRD-02, GRD-03) using Server-Sent Events (SSE)
- **SPC Charts**: Run Chart, Bell Curve, X̄ (X-bar) Chart, R Chart — all with live-updating data
- **Process Capability**: Cp, Cpk, Pp, Ppk indices with color-coded status (Excellent / Capable / Monitor / Incapable)
- **OEE Matrix**: Availability, Performance, Quality, and Overall OEE with visual gauges
- **Alert System**: NG part detection, Cpk threshold alerts, slide-in drawer + toast notifications
- **Multi-machine View**: Overview table + per-machine drill-down
- **Shift & Date Filters**: Filter data by Shift A/B/C and any historical date
- **PDF / Print Export**: Clean A4 print layout with all charts

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3 (built-in `http.server`) |
| Database | SQLite 3 (built-in, zero setup) |
| Real-time | Server-Sent Events (SSE) |
| Charts | Chart.js 4.4 |
| Frontend | Vanilla HTML, CSS, JavaScript |
| **No npm, no pip, no installs required** | ✅ |

---

## How to Run

**Requirements:** Python 3 (comes pre-installed on Mac/Linux)

```bash
# 1. Clone the repo
git clone https://github.com/harish-e-g/prowesstics-spc-dashboard.git

# 2. Go into the folder
cd prowesstics-spc-dashboard

# 3. Start the server
python3 server.py

# 4. Open your browser
# Visit: http://localhost:3001
```

The dashboard will automatically:
- Create the SQLite database on first run
- Seed 25 historical readings per machine
- Start generating live readings every 8 seconds

---

## Features Breakdown

### Run Chart
Shows dimensional measurements over time with USL, LSL, Mean, and Nominal reference lines. NG points are highlighted in red.

### Bell Curve
Plots the normal distribution of measurements against spec limits — shows whether the process is centred and capable.

### X̄ & R Charts
Industry-standard SPC control charts using subgroups of n=5. Includes UCL, LCL, and Centre Line calculated using standard SPC constants (A2=0.577, D4=2.114).

### SPC Indices
- **Cp** — Process potential (short-term)
- **Cpk** — Process capability (centred, short-term)
- **Pp** — Process performance (long-term)
- **Ppk** — Process performance (centred, long-term)

### OEE Matrix
- **Availability** — Planned vs actual uptime
- **Performance** — Actual vs ideal cycle time
- **Quality** — First-pass yield
- **OEE** = Availability × Performance × Quality

---

## Project Structure

```
prowesstics-spc-dashboard/
├── server.py              # Python HTTP server + SQLite + SSE + Simulator
├── public/
│   ├── index.html         # Dashboard HTML structure
│   ├── style.css          # Dark theme stylesheet + print styles
│   ├── dashboard.js       # Charts, SSE, alerts, filters, PDF export
│   └── demo-backend.js    # In-browser simulator for the static live demo
├── .github/workflows/
│   └── deploy-pages.yml   # Publishes public/ to GitHub Pages
└── README.md
```

---

## Industry Context

This dashboard is a mockup for the **automotive component manufacturing** sector, inspired by real production floor requirements. The use case involves precision-engineered parts where dimensional accuracy (measured in microns) is critical. SPC is used to monitor and control grinding processes to ensure parts stay within tolerance before they reach the assembly line.

---

## Skills Demonstrated

`Python` `SQLite` `REST API` `Server-Sent Events` `JavaScript` `Chart.js` `SPC / Statistical Analysis` `Manufacturing Domain Knowledge` `Responsive Web Design` `Real-time Data Streaming`

---

*Built as a production dashboard mockup. Data is simulated for demonstration purposes.*
