# 🏁 F1 Telemetry Dashboard

An interactive data-driven dashboard for analysing Formula 1 race telemetry using the FastF1 API.  
Built with Streamlit, this project enables intuitive exploration of race performance, driver comparisons, and track-level insights.

🔗 **Live Demo:** https://live-f1-dashboard.streamlit.app/

---

## 🚀 Overview

This dashboard provides a clean and structured interface to explore Formula 1 data across different seasons and races. It combines telemetry processing, data visualisation, and interactive UI components to deliver insights similar to those used in motorsport analysis.

---

## ✨ Key Features

- **Race Results Viewer**  
  Display official race classifications for any selected event and session.

- **Fastest Lap Identification**  
  Quickly determine the fastest lap and driver performance highlights.

- **Lap Time Analysis**  
  Visualize lap-by-lap performance to understand consistency and degradation.

- **Driver Telemetry Comparison**  
  Compare speed traces of two drivers across the circuit to identify performance differences.

- **Track Speed Heatmap**  
  Map driver speed across the track layout to highlight braking zones and straights.

- **Track Dominance Visualization**  
  Identify which driver is faster at specific sections of the track.

---

## 🧠 Technical Approach

The application follows a structured pipeline:

1. **Data Acquisition**  
   Race and telemetry data are fetched using the FastF1 API.

2. **Data Processing**  
   Lap times, telemetry signals, and positional data are cleaned and structured using Pandas.

3. **Visualization**  
   Matplotlib is used to generate performance plots and track-based visualizations.

4. **User Interface**  
   Streamlit provides an interactive frontend for selecting races, sessions, and drivers.

---

## 🛠️ Tech Stack

- **Python**
- **Streamlit**
- **FastF1**
- **Pandas**
- **Matplotlib**
- **NumPy**

---

## 📦 Local Setup

Clone the repository and run locally:

```bash
git clone https://github.com/YOUR_USERNAME/f1-dashboard.git
cd f1-dashboard
pip install -r requirements.txt
streamlit run app.py
