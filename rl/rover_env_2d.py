
# Defines TopDownRoverEnv(gym.Env) with your discrete actions (0: Forward, 1: Backward, 2: Left, 3: Right), randomized obstacles, and OpenCV visualization.

import cv2
import numpy as np
import gymnasium as gym
from gymnasium import spaces

class RoverTopDown2DEnv(gym.Env):
    def __init__(self, render_mode=None):
        super().__init__()
        self.render_mode = render_mode
        self.width = 400
        self.height = 400
        self.rover_radius = 10
        self.goal_radius = 14

        self.action_space = spaces.Discrete(4)

        self.grid_size = 64
        self.observation_space = spaces.Box(
            low=-1.0, high=1.0, shape=(self.grid_size * self.grid_size + 4,), dtype=np.float32
        )

        self.obstacles = [
            (110, 70, 160, 240),
            (230, 150, 285, 330),
            (130, 300, 190, 350),
        ]

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.x = 45.0
        self.y = 45.0
        self.angle = 0.0 
        self.goal_x = 350.0
        self.goal_y = 350.0
        self.steps = 0
        self.prev_dist = self._goal_dist()
        return self._get_obs(), {}

    def _goal_dist(self):
        return float(np.hypot(self.goal_x - self.x, self.goal_y - self.y))

    def _get_obs(self):
        arena = np.zeros((self.height, self.width), dtype=np.uint8)
        cv2.rectangle(arena, (0, 0), (self.width - 1, self.height - 1), 255, 6)
        for (x1, y1, x2, y2) in self.obstacles:
            cv2.rectangle(arena, (x1, y1), (x2, y2), 255, -1)

        pad = 100
        padded = cv2.copyMakeBorder(arena, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
        cx, cy = int(self.x) + pad, int(self.y) + pad
        M = cv2.getRotationMatrix2D((cx, cy), np.degrees(self.angle) + 90, 1.0)
        rotated = cv2.warpAffine(padded, M, (padded.shape[1], padded.shape[0]))
        local_patch = rotated[cy - 90:cy + 10, cx - 50:cx + 50]

        grid_64 = cv2.resize(local_patch, (self.grid_size, self.grid_size), interpolation=cv2.INTER_AREA)
        flat_grid = (grid_64.flatten() / 255.0).astype(np.float32)

        dx = (self.goal_x - self.x) / self.width
        dy = (self.goal_y - self.y) / self.height
        state_vec = np.array([dx, dy, np.sin(self.angle), np.cos(self.angle)], dtype=np.float32)

        return np.concatenate([flat_grid, state_vec])

    def _hit_obstacle(self):
        if (self.x - self.rover_radius <= 4 or self.x + self.rover_radius >= self.width - 4 or
            self.y - self.rover_radius <= 4 or self.y + self.rover_radius >= self.height - 4):
            return True
        for (x1, y1, x2, y2) in self.obstacles:
            cx = np.clip(self.x, x1, x2)
            cy = np.clip(self.y, y1, y2)
            if np.hypot(self.x - cx, self.y - cy) < self.rover_radius:
                return True
        return False

    def step(self, action):
        self.steps += 1
        fwd_speed = 6.0
        rev_speed = 4.0
        turn_step = 0.25 

        if action == 0:   
            self.x += fwd_speed * np.cos(self.angle)
            self.y += fwd_speed * np.sin(self.angle)
        elif action == 1:  
            self.x -= rev_speed * np.cos(self.angle)
            self.y -= rev_speed * np.sin(self.angle)
        elif action == 2: 
            self.angle -= turn_step
        elif action == 3: 
            self.angle += turn_step

        dist = self._goal_dist()
        reward = (self.prev_dist - dist) * 0.5 - 0.05
        if action == 1:
            reward -= 0.04 
        self.prev_dist = dist

        terminated = False
        if self._hit_obstacle():
            reward = -50.0
            terminated = True
        elif dist <= (self.rover_radius + self.goal_radius):
            reward = 100.0
            terminated = True

        if self.render_mode == "human":
            self.render()

        return self._get_obs(), reward, terminated, self.steps >= 400, {}

    def render(self):
        canvas = np.full((self.height, self.width, 3), 240, dtype=np.uint8)
        cv2.rectangle(canvas, (0, 0), (self.width - 1, self.height - 1), (40, 40, 40), 4)

        for (x1, y1, x2, y2) in self.obstacles:
            cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 0, 230), -1)

        cv2.circle(canvas, (int(self.goal_x), int(self.goal_y)), self.goal_radius, (0, 200, 0), -1)

        rx, ry = int(self.x), int(self.y)
        cv2.circle(canvas, (rx, ry), self.rover_radius, (220, 90, 0), -1)
        hx = int(rx + (self.rover_radius + 6) * np.cos(self.angle))
        hy = int(ry + (self.rover_radius + 6) * np.sin(self.angle))
        cv2.line(canvas, (rx, ry), (hx, hy), (0, 0, 0), 2)

        cv2.imshow("2D Top-Down RL Rover", canvas)
        cv2.waitKey(25)

    def close(self):
        cv2.destroyAllWindows()
