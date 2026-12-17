# runs  (PPO RL) in rover_env_2d.py, saving the trained brain as ppo_rover_policy.zip.

import cv2
import numpy as np
from stable_baselines3 import PPO
from rover_env_2d import RoverTopDown2DEnv
from vision_2d import camera_3d_to_2d_grid

MODEL_PATH = "rl/ppo_rover_2d"

def train():
    env = RoverTopDown2DEnv()
    model = PPO("MlpPolicy", env, learning_rate=3e-4, n_steps=1024, batch_size=64, verbose=1)
    print("Training Pure RL Rover in 2D Top-Down Environment...")
    model.learn(total_timesteps=75000)
    model.save(MODEL_PATH)
    print(f"Model saved to {MODEL_PATH}.zip")

def test_sim():
    model = PPO.load(MODEL_PATH)
    env = RoverTopDown2DEnv(render_mode="human")
    obs, _ = env.reset()
    for _ in range(800):
        action, _ = model.predict(obs, deterministic=True)
        obs, reward, terminated, truncated, _ = env.step(int(action))
        if terminated or truncated:
            obs, _ = env.reset()
    env.close()

class LiveRoverController:
    def __init__(self, model_path=MODEL_PATH):
        self.model = PPO.load(model_path)

    def predict_from_esp32(self, bgr_320x240: np.ndarray, rover_pose: tuple, goal_pose: tuple) -> int:

        flat_grid = camera_3d_to_2d_grid(bgr_320x240)
        rx, ry, angle = rover_pose
        gx, gy = goal_pose
        dx = (gx - rx) / 400.0
        dy = (gy - ry) / 400.0
        state_vec = np.array([dx, dy, np.sin(angle), np.cos(angle)], dtype=np.float32)

        obs = np.concatenate([flat_grid, state_vec])
        action, _ = self.model.predict(obs, deterministic=True)
        return int(action)

if __name__ == "__main__":
    train()
    test_sim()
