import os
import streamlit as st
import requests
from dotenv import load_dotenv
import google.generativeai as genai
import urllib.parse  # Import the urllib.parse module
import pandas as pd  # Import Pandas for map and chart data
import folium  # --- NEW: Import Folium for interactive maps ---
import streamlit.components.v1 as components # --- NEW: To display Folium HTML ---

# Load environment variables
load_dotenv()
WAQI_TOKEN = os.getenv("WAQI_API_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# --- Robust Configuration Check ---
# Check for both API keys at the start.
if not GEMINI_API_KEY:
    st.error("GEMINI_API_KEY not found. Please set it in your .env file.")
    st.stop()
if not WAQI_TOKEN:
    st.error("WAQI_API_TOKEN not found. Please set it in your .env file.")
    st.stop()
    
genai.configure(api_key=GEMINI_API_KEY)


def get_aqi_category(aqi):
    """
    Provides a human-readable category and color for an AQI value.
    """
    try:
        aqi_val = int(aqi)
        if aqi_val <= 50:
            return "Good", "#009966"  # Green
        elif aqi_val <= 100:
            return "Moderate", "#FFDE33"  # Yellow
        elif aqi_val <= 150:
            return "Unhealthy for Sensitive Groups", "#FF9933"  # Orange
        elif aqi_val <= 200:
            return "Unhealthy", "#CC0033"  # Red
        elif aqi_val <= 300:
            return "Very Unhealthy", "#660099"  # Purple
        else:
            return "Hazardous", "#7E0023"  # Maroon
    except (ValueError, TypeError):
        # Handle non-numeric AQI values like 'N/A'
        return "Unknown", "#808080"  # Gray


# --- NEW: Function to fetch nearby stations ---
@st.cache_data(ttl=600)
def fetch_nearby_stations(lat, lon, delta=0.2):
    """
    Fetches all stations within a bounding box centered on the given lat/lon.
    A smaller delta (e.g., 0.2) focuses on a more local area.
    """
    try:
        lat1 = lat - delta
        lon1 = lon - delta
        lat2 = lat + delta
        lon2 = lon + delta
        
        bounds = f"{lat1},{lon1},{lat2},{lon2}"
        # --- FIX: Corrected https. to https:// ---
        url = f"https://api.waqi.info/map/bounds/?latlng={bounds}&token={WAQI_TOKEN}"
        
        resp = requests.get(url).json()
        if resp.get("status") == "ok":
            stations = resp.get("data", [])
            # Filter for stations that have a valid 'aqi' and are not just '-'
            valid_stations = [
                s for s in stations 
                if s.get('aqi') and s.get('aqi') != '-' and s.get('lat') and s.get('lon')
            ]
            return valid_stations
        else:
            st.warning(f"Could not fetch nearby stations: {resp.get('data')}")
            return []
    except Exception as e:
        st.warning(f"Error fetching nearby stations: {e}")
        return []


@st.cache_data(ttl=600)  # Cache API calls for 10 minutes to avoid rate-limiting
def fetch_aqi(city_or_station: str):
    """
    Fetches AQI data. Tries to find a specific station ID first using /search/.
    If no specific station is found, it queries for the city name directly as a fallback.
    """
    station_uid = None
    
    # --- Step 1: Try to find a specific station UID using the /search/ endpoint ---
    try:
        search_query_encoded = urllib.parse.quote(city_or_station)
        # --- FIX: Corrected https. to https:// ---
        search_url = f"https://api.waqi.info/search/?token={WAQI_TOKEN}&keyword={search_query_encoded}"
        search_resp = requests.get(search_url).json()
        
        if (
            search_resp.get("status") == "ok"
            and search_resp.get("data")
            and len(search_resp["data"]) > 0
        ):
            # Found a potential match. Use the UID of the first result.
            first_result = search_resp["data"][0]
            station_uid = first_result.get("uid")
    except requests.exceptions.RequestException as e:
        st.warning(f"Network error during station search: {e}. Will try general query.")
    except Exception as e:
        st.warning(f"Error during station search: {e}. Will try general query.")
        
    # --- Step 2: Fetch data using UID (if found) or city name (fallback) ---
    if station_uid:
        # Found a specific station ID, use the @{uid} syntax
        feed_query = f"@{station_uid}"
        st.info(f"Found specific station. Fetching data for station ID {station_uid}...")
    else:
        # No specific station ID found, use the original city name query
        feed_query = urllib.parse.quote(city_or_station)
        st.info(f"No specific station match. Fetching general data for '{city_or_station}'...")

    # --- FIX: Corrected https. to https:// ---
    url = f"https://api.waqi.info/feed/{feed_query}/?token={WAQI_TOKEN}"
    
    try:
        resp = requests.get(url).json()
        if resp.get("status") == "ok":
            data = resp["data"]
            aqi = data.get("aqi", "N/A")
            iaqi = data.get("iaqi", {})
            station_name = data.get("city", {}).get("name", "Unknown Station")
            geo = data.get("city", {}).get("geo")
            forecast = data.get("forecast", {}).get("daily", {})
            dominant_pollutant = data.get("dominentpol")
            
            # --- NEW: Get time and weather data ---
            time_s = data.get("time", {}).get("s", "N/A")  # Station time string
            weather_info = {
                p: v.get('v') for p, v in iaqi.items() 
                if p in ['t', 'h', 'p', 'w'] and v.get('v') is not None
            }
            
            # --- MODIFIED: Fetch nearby stations and add to return dict ---
            nearby_stations = []
            if geo and len(geo) == 2:
                # Use the main station's name to avoid duplicates
                nearby_stations = fetch_nearby_stations(geo[0], geo[1])
            
            # --- MODIFIED: Return a dictionary for session state ---
            return {
                "aqi": aqi,
                "iaqi": iaqi,
                "station_name": station_name,
                "geo": geo,
                "forecast": forecast,
                "dominant_pollutant": dominant_pollutant,
                "time_s": time_s,
                "weather_info": weather_info,
                "nearby_stations": nearby_stations,
                "uid": station_uid # --- NEW: Pass the UID for duplicate checking
            }
        else:
            error_message = resp.get("data", "Unknown error or city not found.")
            st.error(f"API Error: {error_message}")
            return None
    except requests.exceptions.RequestException as e:
        st.error(f"Network error while fetching AQI: {e}")
        return None
    except Exception as e:
        st.error(f"An unexpected error occurred: {e}")
        return None


@st.cache_data(ttl=3600)  # Cache AI responses for 1 hour
def ask_ai(prompt: str):
    """
    Sends a prompt to the Gemini model and returns the text response.
    """
    try:
        model = genai.GenerativeModel("gemini-2.0-flash")
        response = model.generate_content(prompt)
        return response.text
    except Exception as e:
        st.error(f"Error communicating with AI model: {e}")
        return "Sorry, I couldn't generate advice at this time."


# --- NEW: Caching function for translation ---
@st.cache_data(ttl=3600)
def translate_text(text: str, target_language: str):
    """
    Translates text into the target language using the AI model.
    Caches the result to avoid repeated API calls.
    """
    if target_language == "English" or not text:
        return text
        
    with st.spinner(f"Translating to {target_language}..."):
        prompt = (
            f"Translate the following text into {target_language}. "
            "Maintain the original formatting (like markdown, new lines, and bullet points) strictly. "
            "Only return the translated text, with no additional pre-amble or explanation.\n\n"
            f"Text to translate:\n\n{text}"
        )
        return ask_ai(prompt)


def main():
    # --- MODIFIED: Title changed ---
    st.title("🌬️ VAYU MITRA")

    # --- MODIFIED: Initialize session state keys ---
    if 'construction' not in st.session_state:
        st.session_state.construction = 'No'
    if 'api_data' not in st.session_state:
        st.session_state.api_data = None
    if 'explanation' not in st.session_state:
        st.session_state.explanation = None
    if 'advice' not in st.session_state:
        st.session_state.advice = None
    if 'followup' not in st.session_state:
        st.session_state.followup = None
    # --- NEW: Add state for sensitive groups ---
    if 'sensitive_groups' not in st.session_state:
        st.session_state.sensitive_groups = []

    # --- NEW: Language Selection ---
    # Place language selector near the top
    # --- MODIFIED: Updated language list for Indian population ---
    languages = ["English", "Hindi", "Bengali", "Telugu", "Marathi", "Tamil", "Urdu", "Gujarati"]
    selected_language = st.selectbox("Select Language:", languages)

    # Updated text input to prompt for more specific locations
    city_query = st.text_input("Enter your city or specific station (e.g., 'Delhi' or 'ITO, Delhi')", "")
    
    st.markdown(
        "_Tip: For best results, try a specific monitoring station name if you know it._"
    )
    # --- MODIFIED: This is now just the UI element ---
    sensitive_groups_selection = st.multiselect(
        "Do you belong to any sensitive groups? (Optional, for personalized advice)",
        ["Athlete/Outdoor Exerciser", "Children", "Elderly", "Respiratory Issues (e.g., Asthma)", "Pregnant"],
        # --- NEW: Set default value from session state to "remember" selection ---
        default=st.session_state.sensitive_groups
    )

    if st.button("Get AQI & Advice") and city_query:
        # Clear old state on new search
        st.session_state.construction = 'No'
        st.session_state.explanation = None
        st.session_state.advice = None # --- NEW: Clear old advice
        st.session_state.followup = None # --- NEW: Clear old followup
        
        # --- NEW: Save the sensitive groups selection to the state ---
        st.session_state.sensitive_groups = sensitive_groups_selection
        
        # --- MODIFIED: Store all data in session state ---
        st.session_state.api_data = fetch_aqi( city_query)
        
        if st.session_state.api_data is None:
            st.error(
                f"Couldn't fetch AQI for '{city_query}'. Check the spelling or try a different city/station."
            )
        else:
            # --- NEW: Generate main advice ONCE and store in state ---
            with st.spinner("Generating personalized AI-powered tips..."):
                data = st.session_state.api_data
                category, _ = get_aqi_category(data["aqi"])
                prompt = (
                    f"Act as a friendly, expert public health advisor for someone in {data['station_name']}.\n"
                    f"The current AQI is {data['aqi']} ({category}).\n"
                    f"The dominant pollutant is {data['dominant_pollutant'] or 'not specified'}.\n"
                )
                
                # --- MODIFIED: Read from session state ---
                if st.session_state.sensitive_groups:
                    prompt += f"I am in the following sensitive groups: {', '.join(st.session_state.sensitive_groups)}.\n"
                
                prompt += (
                    "Based on all this information, provide two simple, actionable, bulleted lists:\n"
                    f"1. **My Personal Health Advice:** Specific tips for me to protect my health right now. Please consider the location ({data['station_name']}) for any culturally-specific or location-aware tips.\n"
                    f"2. **How to Help:** Simple tips for how I can help improve local air quality. Again, make these relevant to {data['station_name']} if possible.\n"
                    "Make the advice easy to understand and empathetic."
                )
                
                st.session_state.advice = ask_ai(prompt)

    # --- NEW: Main rendering block, runs if data exists in session state ---
    if st.session_state.api_data:
        # Unpack data from session state
        data = st.session_state.api_data
        aqi = data["aqi"]
        iaqi = data["iaqi"]
        station_name = data["station_name"]
        geo = data["geo"]
        forecast = data["forecast"]
        dominant_pollutant = data["dominant_pollutant"]
        time_s = data["time_s"]
        weather_info = data["weather_info"]
        nearby_stations = data["nearby_stations"]
        main_station_uid = data.get("uid") # --- NEW: Get the UID
        
        # --- Display AQI with new category and color ---
        category, color = get_aqi_category(aqi)
        st.markdown(
            f"""
            ### Current AQI at **{station_name}**: 
            <h1 style='color: {color}; margin-bottom: 0px;'>{aqi}</h1>
            <h3 style='color: {color}; margin-top: 0px;'>({category})</h3>
            """, 
            unsafe_allow_html=True
        )
        
        # --- Display Last Update Time ---
        if time_s != "N/A":
            st.caption(f"Last updated: {time_s}")
        
        # --- Display Pollutant Chart and Map side-by-side ---
        col1, col2 = st.columns([0.6, 0.4])
        
        pollutant_values = {} # Define in outer scope
        
        with col1:
            st.markdown("##### Pollutant Levels")
            if iaqi:
                # Convert iaqi to a simple dict for the chart
                pollutant_values = {
                    p.upper(): v.get('v') for p, v in iaqi.items() 
                    if v.get('v') is not None and p not in ['aqi', 'w', 'h', 't', 'p']
                }
                if pollutant_values:
                    st.bar_chart(pollutant_values)
                    
                    # --- MODIFIED: AI Pollutant Explainer Button Logic ---
                    if st.button("What do these pollutants mean?"):
                        # --- NEW: Only run if explanation is not already in state ---
                        if st.session_state.explanation is None:
                            with st.spinner("Asking AI to explain..."):
                                pollutants_list = ", ".join(pollutant_values.keys())
                                explain_prompt = (
                                    f"Act as a friendly science teacher. In simple bullet points, "
                                    f"briefly explain what these air pollutants are and their main health effects: {pollutants_list}. "
                                    "Keep it concise."
                                )
                                # Store explanation in session state
                                st.session_state.explanation = ask_ai(prompt)
                else:
                    st.write("Detailed pollutant data is not available for this station.")
            else:
                st.write("Detailed pollutant data is not available for this station.")

        with col2:
            # --- MODIFIED: Map Title ---
            st.markdown("##### Station Location & Nearby Stations")
            if geo and len(geo) == 2:
                # --- MODIFIED: Build map data with multiple points ---
                # --- NEW: Create Folium Map ---
                map_center = [geo[0], geo[1]]
                m = folium.Map(location=map_center, zoom_start=11)

                # --- NEW: Add main station marker ---
                tooltip_main = f"<b>(Main) {station_name}</b><br>AQI: {aqi}"
                folium.Marker(
                    location=[geo[0], geo[1]],
                    tooltip=tooltip_main,
                    icon=folium.Icon(color='red', icon='star')
                ).add_to(m)
                
                # --- NEW: Add nearby stations ---
                if nearby_stations:
                    for station in nearby_stations:
                        # --- FIX: New duplicate check logic ---
                        nearby_uid = station.get('uid')
                        is_duplicate = False
                        
                        if main_station_uid is not None:
                            if nearby_uid == main_station_uid:
                                is_duplicate = True
                        else:
                            # Fallback check if main station had no UID (e.g., city query)
                            if (abs(float(station.get('lat')) - geo[0]) < 0.001 and
                                abs(float(station.get('lon')) - geo[1]) < 0.001):
                                is_duplicate = True

                        if not is_duplicate:
                            try:
                                station_name_nearby = station.get('station', {}).get('name', 'Unknown')
                                station_aqi_nearby = station.get('aqi', 'N/A')
                                tooltip_nearby = f"<b>{station_name_nearby}</b><br>AQI: {station_aqi_nearby}"
                                folium.Marker(
                                    location=[float(station.get('lat')), float(station.get('lon'))],
                                    tooltip=tooltip_nearby,
                                    icon=folium.Icon(color='blue', icon='info-sign')
                                ).add_to(m)
                            except (ValueError, TypeError):
                                continue # Skip if lat/lon is invalid
                
                # --- NEW: Convert map to HTML and display ---
                map_html = m._repr_html_()
                components.html(map_html, height=400)
                
            else:
                st.write("Location data not available for this station.")
        
        # --- NEW: Display explanation if it exists in state ---
        if st.session_state.explanation:
            # --- MODIFIED: Translate text before displaying ---
            explanation_to_display = translate_text(st.session_state.explanation, selected_language)
            st.markdown(explanation_to_display)
        
        # --- Weather Data Expander ---
        if weather_info:
            with st.expander("See Current Weather Conditions"):
                metric_map = {
                    't': "Temp", 'h': "Humidity", 'w': "Wind", 'p': "Pressure"
                }
                unit_map = {
                    't': "°C", 'h': "%", 'w': "m/s", 'p': "mb"
                }
                
                # Filter to only keys we can display
                displayable_weather = {k: v for k, v in weather_info.items() if k in metric_map}
                
                if displayable_weather:
                    cols = st.columns(len(displayable_weather))
                    i = 0
                    for key, value in displayable_weather.items():
                        cols[i].metric(label=metric_map[key], value=f"{value} {unit_map[key]}")
                        i += 1
                else:
                    st.write("No detailed weather data available for this station.")

        # --- Display Forecast ---
        if forecast and ('pm25' in forecast or 'o3' in forecast):
            # Use pm25 forecast by default, fallback to o3
            forecast_pollutant = 'pm25' if 'pm25' in forecast else 'o3'
            forecast_days = forecast[forecast_pollutant][:3] # Get next 3 days
            
            if forecast_days:
                st.markdown(f"#### 📅 {forecast_pollutant.upper()} Forecast")
                cols = st.columns(len(forecast_days))
                for i, day_data in enumerate(forecast_days):
                    with cols[i]:
                        # Format date to be more readable
                        day_name = pd.to_datetime(day_data['day']).strftime('%a, %b %d')
                        st.metric(label=day_name, value=f"Avg: {day_data['avg']}")

        # --- Smarter AI Prompt (MODIFIED: Now reads from state) ---
        if st.session_state.advice:
            st.markdown("#### 💡 AI-powered Tips")
            # --- MODIFIED: Translate text before displaying ---
            advice_to_display = translate_text(st.session_state.advice, selected_language)
            st.markdown(advice_to_display)
        else:
            # Fallback in case state was cleared, but this shouldn't be hit
            st.warning("Could not load AI advice.")


        # Follow-up question about construction
        st.radio(
            "Is there any construction or activity nearby affecting air quality?",
            ("No", "Yes"),
            key='construction' # Bind to the session state key
        )

        # --- MODIFIED: This logic now runs only if there is data ---
        if st.session_state.construction == "Yes":
            # --- NEW: Check if followup has been generated ---
            if st.session_state.followup is None:
                with st.spinner("Generating additional advice..."):
                    # --- MODIFIED: Updated prompt for location context ---
                    followup_prompt = (
                        f"A user in {st.session_state.api_data['station_name']} reports nearby construction, and the AQI is 'Unhealthy'.\n"
                        # --- MODIFIED: Read from session state ---
                        f"They may also be in these sensitive groups: {', '.join(st.session_state.sensitive_groups) or 'none'}.\n"
                        f"Act as a health advisor. What extra precautions, in a simple bulleted list, "
                        f"should they take to protect their health from dust and other construction-related pollutants? "
                        f"Tailor the advice for someone in {st.session_state.api_data['station_name']} if possible."
                    )
                    # --- NEW: Store in state ---
                    st.session_state.followup = ask_ai(followup_prompt)
            
            # --- NEW: Display from state ---
            st.markdown("#### ⚠️ Additional Advice for Local Activity")
            # --- MODIFIED: Translate text before displaying ---
            followup_to_display = translate_text(st.session_state.followup, selected_language)
            st.markdown(followup_to_display)
        
        elif st.session_state.construction == "No":
             # --- NEW: Clear followup if user clicks "No" ---
             st.session_state.followup = None


if __name__ == "__main__":
    main()