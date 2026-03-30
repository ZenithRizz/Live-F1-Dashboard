# 🏎️ F1 Telemetry Dashboard
**A High-Performance Data Analytics Tool for Formula 1 Race Insights.**

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://live-f1-dashboard.streamlit.app/)
![Python](https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=Streamlit&logoColor=white)
![Pandas](https://img.shields.io/badge/pandas-%23150458.svg?style=for-the-badge&logo=pandas&logoColor=white)
![Matplotlib](https://img.shields.io/badge/Matplotlib-%23ffffff.svg?style=for-the-badge&logo=Matplotlib&logoColor=black)
![FastF1](https://img.shields.io/badge/FastF1-Data_API-red?style=for-the-badge)

---

## 🌐 Live Demo
**Explore the data here:** [live-f1-dashboard.streamlit.app](https://live-f1-dashboard.streamlit.app/)

---

## 🚀 Overview

The **F1 Telemetry Dashboard** is an interactive, engineering-focused web application designed to bridge the gap between raw race data and actionable performance insights. Built using the **FastF1 API**, this tool allows users to dissect Grand Prix weekends with the same granularity as professional pit-wall engineers—comparing driver telemetry, identifying braking points, and visualizing track dominance.

### 🏷️ Project Tags
`#Formula1` `#DataScience` `#Telemetry` `#Python` `#Streamlit` `#DataVisualization` `#MotorsportEngineering` `#FastF1` `#Pandas`

---

## ✨ Key Features

### 📊 Race Strategy & Results
* **Official Classifications:** Full breakdown of race results, grid positions, and session status for any GP.
* **Lap Time Evolution:** Scatter plots and trend lines to visualize tire degradation and driver consistency over a stint.
* **Fastest Lap Identification:** Instant extraction of the peak performance metrics for any driver.

### 🏎️ Advanced Telemetry Analysis
* **Side-by-Side Comparison:** Overlap speed traces ($\text{km/h}$ vs. $\text{Distance}$) between any two drivers to find exactly where time is gained or lost.
* **Cornering Profiles:** Granular analysis of speed and gear changes through specific track coordinates.

### 🗺️ Geospatial Track Visualizations
* **Speed Heatmaps:** A spatial map of the circuit color-coded by velocity, highlighting high-speed sweeps versus heavy braking zones.
* **Micro-Sector Dominance:** A specialized visualization showing which driver was faster in specific segments of the track layout.

---

## 🧠 The Engine Room (Technical Approach)

The application transforms asynchronous telemetry signals into synchronized dataframes through a four-stage pipeline:

1.  **Data Ingestion:** Leveraging the `FastF1` wrapper to interface with the Ergast API and F1’s live timing feeds.
2.  **Signal Processing:** Telemetry samples (Speed, RPM, Throttle, Brake) are resampled and aligned using `Pandas` and `NumPy` to ensure distance-based comparisons are mathematically sound.
3.  **Distance Integration:** Cumulative track distance is derived from velocity data:
    $$d = \int_{t_0}^{t_1} |v(t)| \, dt$$
4.  **UI Orchestration:** A reactive frontend built with `Streamlit`, utilizing `@st.cache_data` to minimize API latency and ensure smooth transitions between driver selections.

---

## 🛠️ Tech Stack

| Category | Tools |
| :--- | :--- |
| **Language** | Python 3.9+ |
| **Data Handling** | Pandas, NumPy |
| **Telemetry API** | FastF1 |
| **Frontend** | Streamlit |
| **Visualization** | Matplotlib, Seaborn |

---

## 📦 Local Setup

### Prerequisites
* Python 3.9 or higher
* A stable internet connection (required for initial data fetching)

### Installation
1. **Clone the Repository**
   ```bash
   git clone [https://github.com/YOUR_USERNAME/f1-dashboard.git](https://github.com/YOUR_USERNAME/f1-dashboard.git)
   cd f1-dashboard
