<!-- # Route_Optimizer
This repository contains solution for route optimization along with experimentation folder containing earlier versions of solution

# Initial Setup 

> **Sanitised reference implementation.** This is a public copy of a private client project. Client, product and people names, hosts, keys and all data are replaced with made-up values; no client data, screenshots or source files are included. Git history starts fresh.

1. Create a virtual environment, use command:
python -m venv <environment name>

2. Create a .streamlit folder, inside it - create a secrets.toml file. Keep your API key inside the toml file

3. Activate your virtual enivronment and install dependecies, use command:
pip install -r requirements.txt

# Repo Structure
1. experiments folder: this folder contains all the earlier solutions created which can be used as reference to understand the progress or

2. 'route_main.py' is the final file with the latest code, use command:
'streamlit run route_main.py' to run the code

3. requirements.txt: this file contains all the necessary dependencies, incase you use new libraries, use command:
'pip freeze > requirements.txt' to update the file with lastest library list along with its versions

4. ola_route_map_html: this file was created during experimentation to view the optimized route visually but was not implemented successfully, so you may ignore this file or improve it for usage. 

5. optimized_route.png: this image was generate in one of the earlier solutions to view the optimized route but no longer requried. Its just a sample to view solution progress. -->



# 🗺️ Route Optimizer — Internal Project

This repository contains the internal Streamlit-based tool for **multi-stop route optimization** using the **Ola Maps Route Optimizer API**.  
The tool supports multiple input modes, optimizes stop ordering, and allows navigation using Google Maps.

---

## 🚀 Overview

This project is used internally for:

- Testing Ola Maps route optimization  
- Building field-employee route planners  
- Experimenting with map inputs and automation  
- Rapid prototyping of optimization logic  

The final UI allows:

- Adding locations (form, table, or interactive map)
- Calling Ola Maps Route Optimizer
- Viewing optimized stop order and turn-by-turn details
- Opening optimized routes directly in Google Maps
- Maintaining route history (with per-route delete)

---

## 📦 Setup Instructions

1. Create a virtual environment
python -m venv .venv

2. Activate the environment
Windows: .venv\Scripts\activate
macOS/Linux: source .venv/bin/activate

3. Install dependencies
pip install -r requirements.txt

4. Add Ola Maps API key
Create: a folder named .streamlit
Inside it create: a file named secrets.toml
Inside it place your key: OLA_MAP_API_KEY = "your_api_key_here"

## ▶️ Running the Application
The main app file is: route_main.py

Run it using:
streamlit run route_main.py

## 📁 Repository Structure

Route_Optimizer/
│
├── experiments/               # Archived prototypes / older versions
│
├── route_main.py              # Final Production UI
│
├── requirements.txt           # Dependencies for the environment
│
├── ola_route_map_html         # Early experimental visualization (unused)
│
├── optimized_route.png        # Example output from older versions
│
└── README.md                  # Developer instructions

## 🛠 Development Notes
## Updating Dependencies
Whenever installing new libraries: pip freeze > requirements.txt

## Internal Use Only
This repo is private and intended only for internal engineering usage.
Not meant for production deployment without further review.

## API Key Access
Ensure the key in .streamlit/secrets.toml is managed securely and rotated as needed.

## 🧪 Experiments Folder
The experiments/ directory contains:

- Early design iterations
- Scrapped UI ideas
- Test scripts
- Route drawing prototypes
Feel free to reference them when adding new features.

## 📌 Roadmap (Optional Internal Notes)

- Add caching layer for repeated routes
- Improve map rendering using Folium or Kepler
- Add export-to-CSV for optimized route
- Integrate distance/time charts
- Add support for different travel modes