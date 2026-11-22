"""Optional separation child; runs only in .venv-music, never in the clipping app."""
import logging
import os
from pathlib import Path
import sys

MODEL='UVR-MDX-NET-Inst_HQ_3.onnx'

def main():
    source,output,cache=map(Path,sys.argv[1:4])
    output.mkdir(parents=True,exist_ok=True);cache.mkdir(parents=True,exist_ok=True)
    os.environ.setdefault('OMP_NUM_THREADS','4')
    os.environ.setdefault('MKL_NUM_THREADS','4')
    import torch
    torch.set_num_threads(4)
    from audio_separator.separator import Separator
    separator=Separator(log_level=logging.INFO,model_file_dir=str(cache),output_dir=str(output),output_format='WAV',output_single_stem='Vocals',use_soundfile=True,mdx_params={'hop_length':1024,'segment_size':256,'overlap':.25,'batch_size':1,'enable_denoise':False})
    separator.load_model(model_filename=MODEL)
    separator.separate(str(source),{'Vocals':'vocals'})
    if not (output/'vocals.wav').is_file():raise RuntimeError('Vocal output missing')
if __name__=='__main__':main()
