# Project Specification: Clock Beat Error Monitor (CLI)

### **Objective**
Develop a Python CLI tool that uses the MacBook’s microphone to detect the mechanical "ticks" of a grandfather clock and calculate the **Beat Error** in real-time.

### **Technical Requirements**
* **Language:** Python 3.x
* **Core Libraries:** `sounddevice` (audio input), `numpy` (math), `scipy` (peak detection and filtering).
* **Environment:** macOS (handle core audio input).

### **Functional Requirements**

#### **1. Audio Input Stream**
* Initialize an input stream using `sounddevice` at a sample rate of 44,100 Hz.
* Process audio in chunks (suggested 1–2 seconds per buffer) to ensure real-time feedback.

#### **2. Signal Processing Pipeline**
For each audio buffer:
* **High-Pass Filter:** Apply a Butterworth high-pass filter (cutoff ~500Hz) to remove low-frequency room noise and hum.
* **Normalization:** Normalize the signal to ensure consistent peak detection regardless of microphone distance.
* **Absolute Envelope:** Work with the absolute value of the signal to identify energy spikes.
* **Peak Detection:** Use `scipy.signal.find_peaks` with the following constraints:
    * `height`: A threshold based on the average volume of the buffer.
    * `distance`: Minimum distance between peaks (for a grandfather clock, this should be ~0.5 seconds, as most beat once per second).

You will likely need to tweak the **`prominence`** or **`height`** in the `find_peaks` function. Since a grandfather clock has a very rhythmic signature, you will have to automatically calibrate the threshold by measuring the ambient noise floor for 3 seconds before starting the measurement.

#### **3. Calculations & Logic**
* **Timestamps:** Convert peak indices into precise timestamps (seconds).
* **Delta Calculation:** Calculate the time difference between consecutive peaks:
    * $\Delta t_n = p_{n} - p_{n-1}$
* **Beat Error:** Compare the "Tick-Tock" interval to the "Tock-Tick" interval.
    * $Beat Error = | \Delta t_{odd} - \Delta t_{even} |$
* **Rolling Average:** Maintain a rolling average of the last 10–20 beats to smooth out minor environmental noise.

#### **4. CLI Output**
* Print a clean line for every detected beat showing:
    1.  Instantaneous Interval (seconds).
    2.  Current Beat Error (milliseconds).
    3.  A simple ASCII "signal strength" meter based on peak prominence.

---

### **Implementation Steps for the Agent**
1.  **Step 1:** Create a script that lists available audio devices and selects the default MacBook microphone.
2.  **Step 2:** Implement a simple "Listener" class that captures 2 seconds of audio and saves a plot of the waveform to verify the clock is being "seen."
3.  **Step 3:** Implement the `find_peaks` logic and print the time between peaks to the console.
4.  **Step 4:** Implement the Beat Error math and the continuous loop.

### **Safety/Constraint Guardrails for the Agent**
* The clock "Tick" is a transient sound; ensure the `distance` parameter in `find_peaks` prevents double-triggering on the same mechanical click.
* Gracefully handle cases where the microphone picks up a loud "non-clock" noise (like a door closing) by discarding outliers that are +/- 20% away from the expected 1-second beat.

