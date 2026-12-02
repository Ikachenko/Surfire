<h1 align="center">Surfire</h1>
<h3 align="center"> An ESP-32 based forest fire prevention node system, with a server hosted YOLOv8 computer vision based detection and R385 powered surfactant based fire suppression </h3>
<br>
<p align="center">Software Stack</p>
<div align="center"> 
  <img src="https://img.shields.io/badge/YOLO-111F68?logo=yolo&logoColor=fff">
  <img src="https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=fff">
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=000">
  <img src="https://img.shields.io/badge/FastAPI-009485.svg?logo=fastapi&logoColor=white">
  <img src="https://img.shields.io/badge/OpenCV-5C3EE8?logo=opencv&logoColor=fff">
  <img src="https://img.shields.io/badge/HTML-%23E34F26.svg?logo=html5&logoColor=white">
  <img src="https://img.shields.io/badge/CSS-639?logo=css&logoColor=fff">
  <img src="https://img.shields.io/badge/ESP32-e7352c.svg?logo=espressif&logoColor=fff">
  <img src="https://img.shields.io/badge/C++-%2300599C.svg?logo=c%2B%2B&logoColor=white">
</div>
<br>
<p align="center">Resources and Tools Used</p>
<div align="center">
  <img src="https://custom-icon-badges.demolab.com/badge/ChatGPT-74aa9c?logo=openai&logoColor=white">
  <img src="https://img.shields.io/badge/Hugging%20Face-FFD21E?logo=huggingface&logoColor=000">
  <img src="https://custom-icon-badges.demolab.com/badge/Visual%20Studio%20Code-0078d7.svg?logo=visualstudiocode&logoColor=white">
</div>
<br>
<p align="center">Co-Written with</p>
<p align="center">My Peers • My Project Supervisor • and ChatGPT 😭</p>
<br>
<img width="1903" height="958" alt="image" src="https://github.com/user-attachments/assets/9d1d54ae-0f9b-439b-b0fd-3b72f8336f0f" />
<br>


##
<h2>Overview</h2>
<p align="justify">
  &emsp;&emsp;Over the course of 2026, Indonesia has seen some of the biggest forest fire incidents across the country in its history. 
  The fight against these fires have been limited by accessibility of authorities to supervise the vast indonesian forests and their ability to instantly respond to fire threats.
  Another glaring issue is the fact that most Indonesian forest fires happen in peatland forests, where fire can spread underground despite not showing many signs on the surface.
  We created Surfire in an attempt to tackle these issues. Surfire is a modular node system, each node is armed with a camera, an MQ-2 Gas Sensor, and an R385 Diaphragm Pump all controlled under an ESP-32.
  Each node is connected to the FastAPI server via network, and shows up gas sensor metrics and live video feed on the dashboard. The server also hosts a YOLOv8 model, specifically trained
  to detect fire in forests, when the detection confidence reaches a certain threshold, the server sends a command to the respective node to fire the pump. Our design also includes a surfactant based fire suppressant,
   mixing water with decyl glucoside to maximise absorption in peatland grounds. Surfire is a proof-of-concept prototype project, created as our response to the forest fire issues in Indonesia, and as a submission 
   to our school's internal science innovation event. 
 </p>

<h2>Contents</h2>
<ul>
  <li>System workflow</li>
  <li>How it works</li>
    <ul>
      <li>Node system</li>
      <li>IP Camera</li>
      <li>Server</li>
      <li>Dashboard</li>
      <li>YOLOv8 Computer Vision</li>
    </ul>
  <li>The research behind it</li>
    <ul>
      <li>Indonesian forest fires</li>
      <li>Why the surfactant based fire suppressant</li>
      <li>Our technical paper</li>
    </ul>
  <li>Demonstration</li>
  <li>Future plans</li>
  <li>Credits</li>
  <li>Disclaimer</li>
  <li>License</li>
</ul>

<h2>System workflow</h2>

<img width="1452" height="810" alt="Screenshot 2026-11-19 145455" src="https://github.com/user-attachments/assets/d69f2877-31c7-4220-a76d-f308b2732563" />

