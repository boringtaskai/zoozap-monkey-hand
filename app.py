import streamlit as st
import asyncio
import threading
import os
import time
from playwright.async_api import async_playwright
import datetime
import json
import yaml
from capture import Capture
import uuid

# Setup storage
DATA_DIR = "data"
IMAGE_DIR = os.path.join(DATA_DIR, "images")
TRAJECTORY_FILE = os.path.join(DATA_DIR, "trajectories.jsonl")


os.makedirs(IMAGE_DIR, exist_ok=True)

# Initialize Session State 
if "history" not in st.session_state:
    st.session_state.history = []        # history of the capture   

if "plans" not in st.session_state:
    st.session_state.plans = []
    st.session_state.plans.append(str(uuid.uuid4()))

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
    
    capture = Capture(url=st.session_state.bridge_data.get("current_url"),
                      action=st.session_state.bridge_data.get("action"),
                      bbox_2d=st.session_state.bridge_data.get("bbox_2d"),
                      screen_size=st.session_state.bridge_data.get("screen_size"),
                      selector=st.session_state.bridge_data.get("selector"),
                      selector_text=st.session_state.bridge_data.get("selector_text"),
                      distilled_dom=st.session_state.bridge_data.get("distilled_dom_yaml"),
                      screenshot_filename=st.session_state.bridge_data.get("last_screenshot"),
                      screenshot_buffer=st.session_state.bridge_data.get("last_screenshot_buff"))
    
    st.session_state.history.append(capture)

    st.session_state.last_seen_timestamp = st.session_state.bridge_data["timestamp"]
    
    # Trigger a rerun to show the new image immediately
    st.rerun()

def add_plan():
    st.session_state.plans.append(str(uuid.uuid4()))

def delete_plan(plan_id):
    st.session_state.plans.remove(plan_id)

def delete_history(history_id):
    st.session_state.history = [item for item in st.session_state.history if item.screenshot_filename != history_id]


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
                bridge_dict["current_url"] = url
                bridge_dict["action"] = actionObj.get("action", "")
                bridge_dict["bbox_2d"] = json.dumps(actionObj.get("bbox_2d", []))
                bridge_dict["screen_size"] = json.dumps(actionObj.get("screen_size", []))
                bridge_dict["selector"] = actionObj.get("selector", "")
                bridge_dict["selector_text"] = actionObj.get("selector_text", "")
                bridge_dict["distilled_dom_yaml"] = yaml.dump(actionObj.get("distilled_dom", []), sort_keys=False, allow_unicode=True)
                bridge_dict["last_screenshot"] = screenshot_path
                bridge_dict["last_screenshot_buff"] = screenshot_buff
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
                                point: [Math.round(rect.x + rect.width/2), Math.round(rect.y + rect.height/2)]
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
                        bbox_2d: [rect.x, rect.y, rect.width, rect.height],
                        selector:`${tag}${id}${classes}`,
                        selector_text: element.innerText?.substring(0, 20),
                        distilled_dom: elements,
                        screen_size: [window.innerWidth, window.innerHeight]
                    };
                    console.log(actionObj);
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
if st.session_state.history:
    for item in st.session_state.history:
        if item.screenshot_filename:
            history_id = item.screenshot_filename
            st.sidebar.image(item.screenshot_buffer,caption=f"Action: {item.action}(element_id='{item.selector}', bbox_2d={item.bbox_2d})")
            st.sidebar.button(
                "🗑️",
                key=f"delete_history_{history_id}",
                on_click=delete_history,
                use_container_width=True,
                args=(history_id,)
            )
            
else:
    st.sidebar.info("No clicks captured yet.")

st.subheader("Human")
st.session_state.current_objective = st.text_area(
    "Objective",
    value=st.session_state.current_objective,
    help="What the agent is trying to achieve."
)

col1, col2 = st.columns(2)
with col1:
    st.header("GPT")

with col2:
    st.button("➕ Add Plan", type="secondary", use_container_width=True, on_click=add_plan)

st.markdown("""
    <div style="
        font-size:14px;
        color:#888888;
        margin-top:-10px;
    ">
    You can use variable like [SCREEN_SIZE_xx], [ACION_xx], [BBOX_2D_xx], [SELECTOR_xx], [SELECTOR_TEXT_xx], [DISTILLED_DOM_xx] in the thought
    </div>
    """, unsafe_allow_html=True)

# Create dynamic textboxes
plan_thought_values = []

for i, plan_id in enumerate(st.session_state.plans):
    col_input, col_btn = st.columns([20, 1])
    
   
    with col_input:
        plan_thought_value = st.text_area(
            f"Plan - Thought {i+1}",
            key=f"plan_thought_{plan_id}",
            height=150,
            placeholder=f"Please input GPT thought for plan {i+1}"
        )
        plan_thought_values.append(plan_thought_value)
    
    with col_btn:
        st.button(
            "🗑️",
            key=f"delete_plan_{plan_id}",
            on_click=delete_plan,
            args=(plan_id,)
        )


def capture_step():
    """Connects to the running browser, captures state, and saves trajectory."""
    # Connect fresh on every click to avoid Streamlit threading errors!
    try:
        # save the file
        images = []
        conversations = []
        image_anotation_text = ""

        history = []
        if st.session_state.history:
            history = st.session_state.history
            for item in history:    
                with open(item.screenshot_filename, "wb") as f:
                    f.write(item.screenshot_buffer)

                screenshot_filename = os.path.basename(item.screenshot_filename) if item.screenshot_filename else None
                images.append(os.path.join("images",screenshot_filename))
                image_anotation_text += "<image>\n"

        
        content_human = {
            "from": "human",
            "value": f"{image_anotation_text}{st.session_state.current_objective}"
        }

        conversations.append(content_human)

        content_assistant = []

        if st.session_state.plans:
            for i, plan in enumerate(st.session_state.plans):
                plan = plan_thought_values[i]
                for j, item in enumerate(history):   
                    plan = plan.replace(f"[SCREEN_SIZE_{j}]", item.screen_size)
                    plan = plan.replace(f"[ACTION_{j}]", item.action)
                    plan = plan.replace(f"[BBOX_2D_{j}]", item.bbox_2d)
                    plan = plan.replace(f"[SELECTOR_{j}]", item.selector)
                    plan = plan.replace(f"[SELECTOR_TEXT_{j}]", item.selector_text)
                    plan = plan.replace(f"[URL_{j}]", item.url)
                    plan = plan.replace(f"[DISTILLED_DOM_{j}]", item.distilled_dom)                    

                gpt = {
                    "from": "gpt",
                    "value": f"Plan {i}. Thought:{plan}"
                }
                content_assistant.append(gpt)

        conversations.append(content_assistant)


        entry = {
            "image": images,
            "conversations": conversations
        }

        with open(TRAJECTORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        st.session_state.plans = []
        st.session_state.plans.append(str(uuid.uuid4()))
        st.session_state.history = []

        return True
    
    except Exception as e:
        raise e


if st.button("📸 Capture Step", type="primary", use_container_width=True):
    if not st.session_state.current_objective:
        st.error("Please enter an Objective first!")
    elif not st.session_state.plans or not st.session_state.history:
        st.error("Please provide both Thought and Click an element in the target page.")
    else:
        with st.spinner("Capturing state from Chrome..."):
            try:
                capture_step()
                st.success("Step captured successfully!")
                st.rerun()
            except Exception as e:
                st.error(f"Error during capture: {e}")




