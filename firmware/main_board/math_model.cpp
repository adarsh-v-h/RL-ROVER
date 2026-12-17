#include "math_model.h"

#include <Arduino.h>
#include <JPEGDEC.h>
#include <math.h>

#include "config.h"

static JPEGDEC jpeg;

static uint32_t corridorEdges[3] = {0,0,0};
static uint32_t corridorSamples[3] = {0,0,0};
static uint32_t corridorPixels[3] = {0,0,0};
static uint32_t corridorHist[3][8] = {{0}};
static uint32_t cellEdges[3][4] = {{0}};
static uint32_t cellSamples[3][4] = {{0}};

static uint8_t blockedStreak = 0;
static int8_t previousCandidate = -1;

static const float MIN_CORRIDOR_FREE_SCORE = 0.30f;
static const int EDGE_THRESHOLD = 24;

// RGB565 to 8-bit luminance.
static inline uint8_t pixelLuma(uint16_t c) {
  const uint8_t r = ((c >> 11) & 0x1F) * 255 / 31;
  const uint8_t g = ((c >> 5) & 0x3F) * 255 / 63;
  const uint8_t b = (c & 0x1F) * 255 / 31;
  return (uint8_t)((77U*r + 150U*g + 29U*b) >> 8);
}

// JPEGDEC callback. Only the bottom 25% of the frame is analysed.
static int JPEGDraw(JPEGDRAW *pDraw) {
  uint16_t *pixels = pDraw->pPixels;
  const int imageW = jpeg.getWidth();
  const int imageH = jpeg.getHeight();

  if (imageW <= 0 || imageH <= 0) return 1;

  const int roiTop = (imageH * 3) / 4;

  for (int yy = 0; yy < pDraw->iHeight; yy++) {
    const int y = pDraw->y + yy;
    if (y < roiTop || y >= imageH) continue;

    for (int xx = 0; xx < pDraw->iWidth; xx++) {
      const int x = pDraw->x + xx;
      if (x < 0 || x >= imageW) continue;

      const int region = min(2, (x * 3) / imageW);
      const int cell = min(3, ((y - roiTop) * 4) / max(1, imageH - roiTop));
      const int idx = yy * pDraw->iWidth + xx;

      const uint8_t cur = pixelLuma(pixels[idx]);

      corridorPixels[region]++;
      corridorHist[region][cur >> 5]++;

      if (xx > 0) {
        const int diff = abs((int)cur - (int)pixelLuma(pixels[idx - 1]));
        corridorSamples[region]++;
        cellSamples[region][cell]++;
        if (diff >= EDGE_THRESHOLD) {
          corridorEdges[region]++;
          cellEdges[region][cell]++;
        }
      }

      if (yy > 0) {
        const int diff = abs((int)cur - (int)pixelLuma(pixels[idx - pDraw->iWidth]));
        corridorSamples[region]++;
        cellSamples[region][cell]++;
        if (diff >= EDGE_THRESHOLD) {
          corridorEdges[region]++;
          cellEdges[region][cell]++;
        }
      }
    }
  }
  return 1;
}

static void resetCorridorStats() {
  for (int i = 0; i < 3; i++) {
    corridorEdges[i] = 0;
    corridorSamples[i] = 0;
    corridorPixels[i] = 0;

    for (int b = 0; b < 8; b++) corridorHist[i][b] = 0;

    for (int c = 0; c < 4; c++) {
      cellEdges[i][c] = 0;
      cellSamples[i][c] = 0;
    }
  }
}

bool analyseJpegFrame(uint8_t *data, size_t length, int maxSpeed, ShadowDecision &result) {
  resetCorridorStats();

  if (!jpeg.openRAM(data, (int)length, JPEGDraw)) return false;

  const int w = jpeg.getWidth();
  const int h = jpeg.getHeight();

  if (w <= 0 || h <= 0) {
    jpeg.close();
    return false;
  }

  const bool ok = jpeg.decode(0, 0, 0);
  jpeg.close();

  if (!ok) return false;

  float freeScore[3] = {0,0,0};
  float entropy[3] = {0,0,0};
  float edgeDensity[3] = {0,0,0};
  float spatialPenalty[3] = {0,0,0};

  for (int i = 0; i < 3; i++) {
    if (corridorSamples[i]) {
      edgeDensity[i] = (float)corridorEdges[i] / corridorSamples[i];
    }

    if (corridorPixels[i]) {
      for (int bin = 0; bin < 8; bin++) {
        if (!corridorHist[i][bin]) continue;

        const float p = (float)corridorHist[i][bin] / corridorPixels[i];
        entropy[i] -= p * logf(p);
      }
      entropy[i] /= 2.07944f;
    }

    float weighted = 0;
    float weights = 0;

    for (int c = 0; c < 4; c++) {
      if (!cellSamples[i][c]) continue;

      const float e = (float)cellEdges[i][c] / cellSamples[i][c];
      const float wt = (float)(c + 1);

      weighted += e * wt;
      weights += wt;
    }

    if (weights > 0) spatialPenalty[i] = weighted / weights;

    const float edgeTerm = constrain(edgeDensity[i] / 0.28f, 0.0f, 1.0f);
    const float nearTerm = constrain(spatialPenalty[i] / 0.28f, 0.0f, 1.0f);
    const float textureTerm = constrain(entropy[i], 0.0f, 1.0f);

    const float congestion =
      0.40f * edgeTerm +
      0.40f * nearTerm +
      0.20f * textureTerm;

    freeScore[i] = 1.0f - congestion;

    if (corridorPixels[i] < 80 || corridorSamples[i] < 80) {
      freeScore[i] = 0.0f;
    }
  }

  const float physicalFree[3] = {
    freeScore[SWAP_IMAGE_SIDES ? 2 : 0],
    freeScore[1],
    freeScore[SWAP_IMAGE_SIDES ? 0 : 2]
  };

  result.leftScore = physicalFree[0];
  result.centreScore = physicalFree[1];
  result.rightScore = physicalFree[2];

  // Prefer centre when scores are tied.
  int best = 1;

  if (physicalFree[0] > physicalFree[best]) best = 0;
  if (physicalFree[2] > physicalFree[best]) best = 2;

  int second =
    (best == 0) ? (physicalFree[1] > physicalFree[2] ? 1 : 2) :
    (best == 1) ? (physicalFree[0] > physicalFree[2] ? 0 : 2) :
                  (physicalFree[0] > physicalFree[1] ? 0 : 1);

  result.confidence = constrain(
    (physicalFree[best] - physicalFree[second]) /
    max(0.08f, physicalFree[best]),
    0.0f, 1.0f
  );

  const bool allPoor =
    physicalFree[0] < MIN_CORRIDOR_FREE_SCORE &&
    physicalFree[1] < MIN_CORRIDOR_FREE_SCORE &&
    physicalFree[2] < MIN_CORRIDOR_FREE_SCORE;

  if (allPoor) {
    if (blockedStreak < 3) blockedStreak++;
  } else {
    blockedStreak = 0;
  }

  const int base = constrain(maxSpeed, 80, 170);

  if (blockedStreak >= 2) {
    result.decision = "blocked";
    result.label = "ALL CORRIDORS CROWDED";
    result.steering = 0;
    result.leftPower = result.rightPower = 0;
    previousCandidate = -1;
  }
  else if (physicalFree[best] < MIN_CORRIDOR_FREE_SCORE) {
    result.decision = "blocked";
    result.label = "NO SAFE VISUAL PATH";
    result.steering = 0;
    result.leftPower = result.rightPower = 0;
    previousCandidate = -1;
  }
  else {
    int8_t candidate = (best == 0) ? 0 : (best == 2) ? 2 : 1;

    const float advantage = physicalFree[best] - physicalFree[second];

    // Avoid rapid left-right oscillation when scores are almost equal.
    if (candidate != previousCandidate &&
        advantage < 0.045f &&
        previousCandidate >= 0 &&
        physicalFree[(int)previousCandidate] >= MIN_CORRIDOR_FREE_SCORE) {
      candidate = previousCandidate;
    }

    previousCandidate = candidate;

    if (candidate == 0) {
      result.decision = "left";
      result.label = "LEFT";
      result.steering = -1;
      result.leftPower = (int)(base * 0.45f);
      result.rightPower = base;
    }
    else if (candidate == 2) {
      result.decision = "right";
      result.label = "RIGHT";
      result.steering = 1;
      result.leftPower = base;
      result.rightPower = (int)(base * 0.45f);
    }
    else {
      result.decision = "forward";
      result.label = "CENTRE";
      result.steering = 0;
      result.leftPower = base;
      result.rightPower = base;
    }
  }

  return true;
}
