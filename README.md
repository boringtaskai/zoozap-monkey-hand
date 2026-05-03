# AgentBuilder-VL 🤖

AgentBuilder-VL is a professional-grade web-agent data collection tool designed to generate high-quality **Expert Trajectories** for training Vision-Language Models (VLMs) like Qwen2-VL or Qwen3-VL.

It allows a human expert to browse the web using a real browser while simultaneously recording the **Visual (Screenshot)**, **Semantic (Distilled DOM)**, **Cognitive (Chain-of-Thought)**, and **Action (JSON Command)** components of a web task.

## ✨ Key Features

- **Human-in-the-Loop**: Uses Playwright in `headful` mode, allowing you to interact with websites (login, scroll, click) just like a normal user.
- **DOM Distillation**: Automatically strips away the noise of raw HTML, extracting only interactive elements and their bounding boxes to keep the context window clean and efficient.
- **Qwen3-VL Standard Format**: Saves data directly into `.jsonl` format, perfectly structured for training multimodal agents.
- **Session Persistence**: Keeps cookies and sessions alive throughout an "episode" so you can perform multi-step interactions.
- **Streamlit Powered**: A clean, intuitive UI for annotating thoughts and actions in real-time.

## 🚀 Getting Started

### 1. Prerequisites

- Python 3.11+
- `pip`

### 2. Installation

Clone the repository and install the required dependencies:

```bash
# Install Python dependencies
pip install -r requirements.txt

# Install Playwright browser binaries
playwright install chromium
```

### 3. Running the App

Launch the Streamlit interface:

```bash
streamlit run app.py
```

## 🛠️ How to Use

1. **Start the Browser**: In the Streamlit sidebar, click **🚀 Start Browser**. A Chromium window will appear.
2. **Set Objective**: In the sidebar, enter the goal (e.g., *"Find a Sony camera under $500 on Amazon"*).
3. **Interact**: Perform actions in the Chromium window (search, click, navigate).
4. **Annotate**:
   - **Thought**: In the Streamlit UI, explain *why* you are taking the next step (e.g., *"I am clicking the search bar to type the product name"*).
   - **Action**: Enter the JSON command representing the click or input (e.g., `{"action": "click", "point": [450, 300]}`).
5. **Capture**: Click **📸 Capture Step**. The tool will capture the screenshot, distill the DOM, and save the trajectory.
6. **Finish**: Once the task is complete, click **🧹 Finish Episode** to reset for a new objective.

## 📊 Data Output

All collected data is saved to the `data/` directory:

- `data/trajectories.jsonl`: The dataset containing the interleaved message format.
- `data/images/`: The screenshots captured during each step.

**Example Trajectory Entry:**
```json
{
  "messages": [
    {
      "role": "user",
      "content": [
        {"type": "image", "image": "images/step_timestamp.png"},
        {"type": "text", "text": "Objective: ...\nURL: ...\nSimplified DOM: ..."}
      ]
    },
    {
      "role": "assistant",
      "content": [
        {"type": "text", "text": "Thought: ...\nAction: ..."}
      ]
    }
  ],
  "images": ["data/images/step_timestamp.png"]
}
```
