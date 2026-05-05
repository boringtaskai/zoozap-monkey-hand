import streamlit as st
import asyncio
import threading
import os
import time
from playwright.async_api import async_playwright
import datetime
import json
import yaml

# Setup storage
DATA_DIR = "data"
IMAGE_DIR = os.path.join(DATA_DIR, "images")
TRAJECTORY_FILE = os.path.join(DATA_DIR, "trajectories.jsonl")


os.makedirs(IMAGE_DIR, exist_ok=True)

# Initialize Session State
if "history" not in st.session_state:
    st.session_state.history = []

if 'last_screenshot' not in st.session_state:
    st.session_state.last_screenshot = None

if 'last_screenshot_buff' not in st.session_state:
    st.session_state.last_screenshot_buff = None

if 'action_json' not in st.session_state:
    st.session_state.action_json = ""

if 'current_url' not in st.session_state:
    st.session_state.current_url = ""

if 'distilled_dom_yaml' not in st.session_state:
    st.session_state.distilled_dom_yaml = ""

if 'current_objective' not in st.session_state:
    st.session_state.current_objective = ""

if 'thought' not in st.session_state:
    st.session_state.thought = ""

if "result" not in st.session_state:
    st.session_state.result = None

if "bridge_data" not in st.session_state:
    st.session_state.bridge_data = {"timestamp": 0}
if "last_seen_timestamp" not in st.session_state: # We track this to prevent infinite loops
    st.session_state.last_seen_timestamp = 0

# Check if the background thread has written a newer timestamp to the bridge
if st.session_state.bridge_data.get("timestamp", 0) > st.session_state.last_seen_timestamp:
    

    st.session_state.last_screenshot = st.session_state.bridge_data.get("last_screenshot")
    st.session_state.last_screenshot_buff = st.session_state.bridge_data.get("last_screenshot_buff")
    st.session_state.current_url = st.session_state.bridge_data.get("current_url")
    st.session_state.distilled_dom_yaml = st.session_state.bridge_data.get("distilled_dom_yaml")
    st.session_state.action_json = st.session_state.bridge_data.get("action_json")
    st.session_state.last_seen_timestamp = st.session_state.bridge_data["timestamp"]
    # Trigger a rerun to show the new image immediately
    st.rerun()

def run_playwright_background(url, bridge_dict):
    """Runs the Playwright loop in a separate thread to keep it alive."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def monitor():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False)
            context = await browser.new_context()
            page = await context.new_page()

            # Callback for EVERY click
            async def handle_mousedown(actionObj):
                url = page.url
                step_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                screenshot_filename = f"step_{step_id}.jpeg"
                screenshot_path = os.path.join(IMAGE_DIR, screenshot_filename)
                screenshot_buff = await page.screenshot(quality=70, type="jpeg")

                # Append to history for UI
                bridge_dict["last_screenshot"] = screenshot_path
                bridge_dict["last_screenshot_buff"] = screenshot_buff
                bridge_dict["current_url"] = url
                bridge_dict["distilled_dom_yaml"] = yaml.dump(actionObj.get("distilled_dom", []), sort_keys=False, allow_unicode=True)
                
                del actionObj["distilled_dom"]
                bridge_dict["action_json"] = json.dumps(actionObj)

                bridge_dict["timestamp"] = time.time()
                print(f"Captured: {screenshot_path}")

            await page.expose_function("streamlit_bridge", handle_mousedown)
            
            # Persistent Interceptor
            await page.add_init_script(
                r"""
                window.addEventListener('mousedown', (e) => {
                    


                    const target = e.target.closest('a, button, input, select, textarea, [role="button"]');
                    if (!target) return; // Only capture clicks on interactive elements
                    

                    const elements = [];
                    const allElements = document.querySelectorAll('a, button, input, select, textarea, [role="button"]');

                    allElements.forEach(el => {
                        const rect = el.getBoundingClientRect();
                        if (rect.width > 0 && rect.height > 0) {
                            elements.push({
                                tagName: el.tagName.toLowerCase(),
                                id: el.id || null,
                                text_content: el.innerText?.trim().substring(0, 100) || "",
                                bounding_box: [rect.x, rect.y, rect.width, rect.height]
                            });
                        }
                    });

                    const element = e.target;
                    const rect = element.getBoundingClientRect();
                    const tag = element.tagName.toLowerCase();
                    const id = element.id ? `#${element.id}` : '';
                    const classes = element.className && typeof element.className === 'string' 
                                    ? `.${element.className.trim().split(/\s+/).join('.')}` 
                                    : '';

                    const actionObj = {
                        action: "click",
                        point: [Math.round(rect.x + rect.width/2), Math.round(rect.y + rect.height/2)],
                        element:`${tag}${id}${classes}`,
                        text: element.innerText?.substring(0, 20),
                        distilled_dom: elements
                    };

                    window.streamlit_bridge(actionObj);
                }, true);
            """)

            await page.goto(url)
            # Keep the loop running forever (or until thread is killed)
            while True:
                await asyncio.sleep(1)

    loop.run_until_complete(monitor())

# --- Streamlit UI ---
st.title("🤖 Zoozap Monkey Trainer")

url_to_monitor = st.text_input("URL to monitor:", "https://ycombinator.com")


if st.button("Start Browser"):
    result_container = {}
    # Start the background thread if not already running
    if "thread_started" not in st.session_state:
        thread = threading.Thread(target=run_playwright_background, args=(url_to_monitor, st.session_state.bridge_data), daemon=True)
        thread.start()
        st.session_state.thread_started = True
        st.success("Monitoring active! Click anything in the browser window.")
    else:
        st.info("Browser is already running in the background.")
    


# Gallery Display
st.sidebar.header("Screenshot & Clicked Element")
if st.session_state.last_screenshot:
    st.sidebar.image(st.session_state.last_screenshot_buff,caption=f"Last View: {st.session_state.current_url}")
else:
    st.sidebar.info("No clicks captured yet.")

st.subheader("Agent Configuration")
st.session_state.current_objective = st.text_area(
    "Objective",
    value=st.session_state.current_objective,
    help="What the agent is trying to achieve."
)

st.session_state.thought = st.text_area(
    "Thought (CoT)",
    value=st.session_state.thought,
    height=150,
    placeholder="Why is this action being taken?"
)

st.session_state.action_json = st.text_area(
    "Action (JSON)",
    value=st.session_state.action_json,
    height=150,
    placeholder='{"action": "click", "point": [450, 300], "element": "#search-btn"}'
)

def capture_step(objective, thought, action_json, distilled_dom_yaml, last_screenshot, last_screenshot_buff, url):
    """Connects to the running browser, captures state, and saves trajectory."""
    # Connect fresh on every click to avoid Streamlit threading errors!
    try:
        # save the file

        with open(last_screenshot, "wb") as f:
            f.write(last_screenshot_buff)
        
        screenshot_filename = os.path.basename(last_screenshot) if last_screenshot else None

        content_user = [
            {"type": "image", "image": f"images/{screenshot_filename}"},
            {"type": "text", "text": f"Objective: {objective}\nURL: {url}\nSimplified DOM:\n{distilled_dom_yaml}"}
        ]

        content_assistant = [
            {"type": "text", "text": f"Thought: {thought}\nAction: {action_json}"}
        ]

        entry = {
            "messages": [
                {"role": "user", "content": content_user},
                {"role": "assistant", "content": content_assistant}
            ],
            "images": [f"data/images/{screenshot_filename}"] if screenshot_filename else []
        }

        with open(TRAJECTORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        return True
    
    except Exception as e:
        raise e


if st.button("📸 Capture Step", type="primary", use_container_width=True):
    if not st.session_state.current_objective:
        st.error("Please enter an Objective first!")
    elif not st.session_state.thought or not st.session_state.action_json:
        st.error("Please provide both Thought and Action!")
    else:
        with st.spinner("Capturing state from Chrome..."):
            try:
                capture_step(
                    st.session_state.current_objective,
                    st.session_state.thought,
                    st.session_state.action_json,
                    st.session_state.distilled_dom_yaml,
                    st.session_state.last_screenshot,
                    st.session_state.last_screenshot_buff,
                    st.session_state.current_url
                )
                st.success("Step captured successfully!")
                st.rerun()
            except Exception as e:
                st.error(f"Error during capture: {e}")




