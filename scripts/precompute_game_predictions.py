"""Store the graphics modes of representative builds in data/pc.db. They are predictions, not measurements."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from game_database import digest, save_predictions
from graphics_estimates import feature_support, graphics_measurements
from pcbuilder import frame_rate_model
from pcbuilder.fps import attach_graphics_modes, estimate_batch, estimate_fps_bundle
from ray_tracing_estimates import rt_data
import rendering_model
from rendering_calibration import calibration_data
from server_catalogs import CPU_CATALOG, GAME_OPTIONS, GPU_CATALOG

MODEL = 'graphics-v6-learned-rendering'
RESOLUTIONS = ('1080', '1440', '2160')
RAM = {'gb': 32}
REFRESH_RATE = 144


def model_revision():
    """Identify the model and the evidence it is calibrated with."""
    return f'{MODEL}:' + digest([list(graphics_measurements()), feature_support(), calibration_data(), rt_data(),
                                   *(path.read_text(encoding='utf-8') for path in (frame_rate_model.MODEL_PATH, rendering_model.MODEL_PATH))])


def predict(gpu, cpu, game, resolution):
    """Return the conditions of one build, and what it reaches with each graphics mode."""
    fps = estimate_fps_bundle(gpu, cpu, RAM, game['id'], resolution, REFRESH_RATE, [game['genre']])
    attach_graphics_modes(fps, gpu, cpu, game['id'], resolution)
    conditions = {
        'gpu': gpu['id'], 'cpu': cpu['id'], 'game': game['id'], 'resolution': resolution, 'preset': 'high',
        'native_options': fps['fps_by_option'], 'bottleneck': fps['bottleneck'],
    }
    return conditions, fps['graphics_modes']


def main():
    cpu = next(part for part in CPU_CATALOG if part['id'] == 'cpu_r7_9800x3d')
    with estimate_batch():
        predictions = [predict(gpu, cpu, game, resolution)
                       for game in GAME_OPTIONS for gpu in GPU_CATALOG for resolution in RESOLUTIONS]
    save_predictions(predictions, model_revision())
    print(f"Stored {len(predictions)} configurations ({RAM['gb']}GB / 9800X3D). HTTP requests never write predictions.")


if __name__ == '__main__':
    main()
