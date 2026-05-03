import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx, add_script_run_ctx
import os
import json
import datetime
import yaml
import subprocess
import requests
import time
from playwright.sync_api import sync_playwright
from PIL import Image
import subprocess
import threading
import queue


# --- Configuration & Setup ---
DATA_DIR = "data"
IMAGE_DIR = os.path.join(DATA_DIR, "images")
TRAJECTORY_FILE = os.path.join(DATA_DIR, "trajectories.jsonl")
CDP_URL = f"http://localhost:9222"



os.makedirs(IMAGE_DIR, exist_ok=True)

st.set_page_config(page_title="ZooZap Monkey Trainer", layout="wide")

# --- Browser Management (Using Subprocess + CDP) ---

def start_browser():
    """Launches a standalone Chrome instance with debugging enabled."""
    # We use a temporary user data dir so it doesn't conflict with your personal Chrome
    user_data_dir = os.path.join(os.getcwd(), "chrome_profile")
    
    # OS-specific Chrome commands (Defaults to common paths, adjust if needed)
    import platform
    if platform.system() == "Windows":
        chrome_cmd = "start chrome"
    elif platform.system() == "Darwin": # macOS
        chrome_cmd = "/Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome"
    else: # Linux
        chrome_cmd = "google-chrome" # or chromium-browser

    cmd = f'{chrome_cmd} --remote-debugging-port=9222 --user-data-dir="{user_data_dir}" --remote-debugging-address=0.0.0.0'
    subprocess.Popen(cmd, shell=True)
    
    # Wait for the debugging port to open
    time.sleep(2)

def is_browser_running():
    """Checks if the Chrome debugging port is active."""
    try:
        response = requests.get(f"{CDP_URL}/json/version", timeout=1)
        return response.status_code == 200
    except:
        return False

# --- Core Logic Functions ---

def distill_dom(page):
    """Extracts only interactive elements and their properties from the page."""
    script = """
    () => {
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
        return elements;
    }
    """
    return page.evaluate(script)

        
def capture_step(objective, thought, action_json):
    """Connects to the running browser, captures state, and saves trajectory."""
    # Connect fresh on every click to avoid Streamlit threading errors!
    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(CDP_URL)
            context = browser.contexts[0]
            page = context.pages[0]
            
            url = page.url
            step_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            screenshot_filename = f"step_{step_id}.png"
            screenshot_path = os.path.join(IMAGE_DIR, screenshot_filename)

            # 1. Take Screenshot
            page.screenshot(path=screenshot_path)

            # 2. Distill DOM
            distilled_dump = distill_dom(page)
            distilled_dom_yaml = yaml.dump(distilled_dump, sort_keys=False, allow_unicode=True)

            # 3. Format JSONL entry
            image_rel_path = f"images/{screenshot_filename}"

            content_user = [
                {"type": "image", "image": image_rel_path},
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
                "images": [f"data/images/{screenshot_filename}"]
            }

            with open(TRAJECTORY_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

            return screenshot_path
        
        except Exception as e:
            raise e
        finally:
            if 'browser' in locals():
                browser.close() # Closes the connection, not the actual browser window

def update_sync_state(objective, thought):
    """Saves current UI text to a file so the background listener can read it."""
    state = {"objective": objective, "thought": thought}
    with open("data/current_state.json", "w") as f:
        json.dump(state, f)

def background_listener_task(main_ctx):
    print("DEBUG: Thread started. Attempting to connect to Windows Chrome...")
    add_script_run_ctx(threading.current_thread(), main_ctx)

    with sync_playwright() as p:
        try:
            # 1. Connect
            browser = p.chromium.connect_over_cdp(CDP_URL)
            context = browser.contexts[0]
            page = context.pages[0]
            print(f"DEBUG: Connected! Current Page: {page.url}")

            # 2. Define the callback
            def handle_click(source, event_data):
                print(f"DEBUG: Python received a click! -> {event_data['element']}")
                st.session_state.action_json = json.dumps(event_data, indent=2)
                st.rerun()

            # 3. Expose the binding
            # We use context instead of page to cover all tabs
            context.expose_binding("python_capture", handle_click)
            print("DEBUG: Bridge 'python_capture' exposed.")

            JS_CODE = """
                if (!window.__agent_injected) {
                window.__agent_injected = true;
                console.log('--- AGENT SCRIPT LOADED ---');
                setTimeout(() => {
                    if (typeof window.python_capture === 'function') {
                        window.python_capture({ action: "ping" }).catch(()=>{});
                    }
                }, 500);

                const captureAction = (e) => {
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
                        text: element.innerText?.substring(0, 20)
                    };
                    window.python_capture(actionObj).catch(()=>{});                   
                };

                window.addEventListener('mousedown', captureAction, true);
                window.python_capture({action: "ping"}).catch(()=>{});
                console.log('🚀 Agent Injected (No Refresh Needed)');
            }
            """
            context.add_init_script(JS_CODE)

             # 4. Handle lazy loading: Re-inject on every new page load
            for page in context.pages:
                try:
                    page.evaluate(JS_CODE)
                except:
                    continue # Skip internal chrome:// pages

            # 5. Keep alive loop (Playwright friendly)
            while browser.is_connected():
                page.wait_for_timeout(500)
                
        except Exception as e:
            print(f"DEBUG: CRITICAL ERROR in Listener: {e}")

# --- Streamlit UI Logic ---

def main():
    if 'last_screenshot' not in st.session_state:
        st.session_state.last_screenshot = None
    if 'current_objective' not in st.session_state:
        st.session_state.current_objective = ""
    if 'thought' not in st.session_state:
        st.session_state.thought = ""
    if 'action_json' not in st.session_state:
        st.session_state.action_json = ""

    st.sidebar.title("ZooZap Monkey Trainer")

    # 1. Browser Controls
    browser_active = is_browser_running()

    if not browser_active:
        if st.sidebar.button("🚀 Start Browser"):
            with st.spinner("Launching Chrome..."):
                start_browser()
                st.success("Browser launched! Please switch to it to navigate.")
                st.rerun()
    else:
        st.sidebar.success("✅ Browser is running")
        st.sidebar.caption("To stop the browser, simply close the Chrome window manually.")
        
        # ADD THIS: A refresh button to trigger the check manually
        if st.sidebar.button("🔄 Refresh Status"):
            st.rerun()
    st.sidebar.divider()

    # 2. Episode Management
    st.sidebar.subheader("Current Episode")
    st.session_state.current_objective = st.sidebar.text_area(
        "Objective",
        value=st.session_state.current_objective,
        help="What the agent is trying to achieve."
    )

    if st.sidebar.button("🧹 Finish Episode"):
        st.session_state.current_objective = ""
        st.session_state.thought = ""
        st.session_state.action_json = ""
        st.session_state.last_screenshot = None
        st.success("Episode cleared!")
        st.rerun()

    # Main UI
    st.title("🤖 Zoozap Monkey Trainer")
    st.caption("Web-Agent Data Collection Tool (Robust CDP Version)")

    update_sync_state(st.session_state.current_objective, st.session_state.thought)

    # --- Sidebar Automation ---
    st.sidebar.subheader("Automation")
    
    if "listener_running" not in st.session_state:
        st.session_state.listener_running = False

    if not st.session_state.listener_running:
        if st.sidebar.button("🎧 Start Auto-Capture Mode"):
            # Start the background thread
            ctx = get_script_run_ctx()
            thread = threading.Thread(target=background_listener_task,args=(ctx,), daemon=True)
            thread.start()
            st.session_state.listener_running = True
            st.rerun()
    else:
        st.sidebar.success("🎧 Listener is ACTIVE")
        if st.sidebar.button("🛑 Stop Listener"):
            st.session_state.listener_running = False
            st.rerun()

    if not browser_active:
        st.info("Please start the browser from the sidebar to begin.")
    else:
        col1, col2 = st.columns([2, 1])

        with col1:
            st.subheader("Live Preview (Last Captured)")
            if st.session_state.last_screenshot:
                try:
                    img = Image.open(st.session_state.last_screenshot)
                    st.image(img, use_container_width=True)
                except Exception as e:
                    st.error(f"Error loading image: {e}")
            else:
                st.info("No screenshot captured yet. Navigate in the Chrome window, then click 'Capture Step'.")

        with col2:
            st.subheader("Step Annotation")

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

            if st.button("📸 Capture Step", type="primary", use_container_width=True):
                if not st.session_state.current_objective:
                    st.error("Please enter an Objective first!")
                elif not st.session_state.thought or not st.session_state.action_json:
                    st.error("Please provide both Thought and Action!")
                else:
                    with st.spinner("Capturing state from Chrome..."):
                        try:
                            path = capture_step(
                                st.session_state.current_objective,
                                st.session_state.thought,
                                st.session_state.action_json
                            )
                            st.session_state.last_screenshot = path
                            st.success("Step captured successfully!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error during capture: {e}")

if __name__ == "__main__":
    main()