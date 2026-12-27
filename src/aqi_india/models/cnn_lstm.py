"""CNN-LSTM: a small CNN reads each day's neighbourhood, an LSTM reads the sequence of days."""

from __future__ import annotations

import torch
from torch import nn


class CNNLSTM(nn.Module):
    """Maps (batch, days, channels, height, width) to (batch, targets).

    Missing predictors arrive as NaN. They are set to 0, the training mean after scaling, and a
    second set of channels tells the network which values were missing.
    """

    def __init__(self, channels: int, targets: int, cnn_channels=(32, 64), lstm_hidden: int = 64,
                 dropout: float = 0.2):
        super().__init__()
        layers, width = [], 2 * channels
        for out in cnn_channels:
            layers += [nn.Conv2d(width, out, 3, padding=1), nn.GroupNorm(8, out), nn.GELU()]
            width = out
        self.cnn = nn.Sequential(*layers)
        # The pooled patch gives context; the centre cell keeps the station's own conditions.
        self.lstm = nn.LSTM(2 * width + 2 * channels, lstm_hidden, batch_first=True)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(lstm_hidden, lstm_hidden),
                                  nn.GELU(), nn.Linear(lstm_hidden, targets))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        batch, days = x.shape[:2]
        x = x.flatten(0, 1)
        x = torch.cat([torch.nan_to_num(x), torch.isnan(x).to(x.dtype)], dim=1)
        z = self.cnn(x)
        mid = x.shape[-1] // 2
        step = torch.cat([z.mean((2, 3)), z[:, :, mid, mid], x[:, :, mid, mid]], dim=1)
        out, _ = self.lstm(step.view(batch, days, -1))
        return self.head(out[:, -1])
