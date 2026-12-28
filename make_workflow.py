# Builds object_swap_api.json, the swap pipeline run.build() fills in:
#   video (working size) + SAM2 mask from clicks + reference image -> Wan2.1 VACE fills the masked area
#   -> the new pixels are blended back into the ORIGINAL video (full resolution, untouched outside the mask, with audio).
import json, sys, pathlib
W, H, OW, OH, FRAMES = 832, 480, 1920, 1080, 33  # placeholders; run.build() sets the real sizes per video
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，"
       "多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走")
LOAD = dict(force_rate=16, frame_load_cap=FRAMES, skip_first_frames=0, select_every_nth=1, format="None")
wf = {
 "1": ["VHS_LoadVideo", dict(video="swap_in.mp4", custom_width=W, custom_height=H, **LOAD)],  # working size for the model
 "21": ["VHS_LoadVideo", dict(video="swap_in.mp4", custom_width=OW, custom_height=OH, **LOAD)],  # original size, same frames
 "2": ["LoadImage", dict(image="swap_obj.png")],
 "3": ["PointsEditor", dict(points_store="{}", coordinates=json.dumps([{"x": W//2, "y": H//2}]), neg_coordinates="[]",
                            bbox_store="{}", bboxes="[]", bbox_format="xyxy", width=W, height=H, normalize=False, bg_image=["1", 0])],
 "4": ["DownloadAndLoadSAM2Model", dict(model="sam2.1_hiera_base_plus.safetensors", segmentor="video", device="mps", precision="fp32")],
 "5": ["Sam2Segmentation", dict(sam2_model=["4", 0], image=["1", 0], keep_model_loaded=False,
                                coordinates_positive=["3", 0], individual_objects=False)],  # negatives wired by run.build only when present
 "6": ["GrowMask", dict(mask=["5", 0], expand=12, tapered_corners=True)],
 "7": ["EmptyImage", dict(width=W, height=H, batch_size=1, color=0x808080)],
 "8": ["ImageCompositeMasked", dict(destination=["1", 0], source=["7", 0], x=0, y=0, resize_source=True, mask=["6", 0])],
 "9": ["UNETLoader", dict(unet_name="wan2.1_vace_1.3B_fp16.safetensors", weight_dtype="default")],
 "10": ["ModelSamplingSD3", dict(model=["9", 0], shift=8.0)],
 "11": ["CLIPLoaderGGUF", dict(clip_name="umt5-xxl-encoder-Q8_0.gguf", type="wan")],
 "12": ["CLIPTextEncode", dict(clip=["11", 0], text="DESCRIBE THE NEW OBJECT HERE")],
 "13": ["CLIPTextEncode", dict(clip=["11", 0], text=NEG)],
 "14": ["VAELoader", dict(vae_name="wan_2.1_vae.safetensors")],
 "15": ["WanVaceToVideo", dict(positive=["12", 0], negative=["13", 0], vae=["14", 0], width=W, height=H, length=FRAMES, batch_size=1,
                               strength=1.0, control_video=["8", 0], control_masks=["6", 0], reference_image=["2", 0])],
 "16": ["KSampler", dict(model=["10", 0], seed=42, steps=12, cfg=6.0, sampler_name="uni_pc", scheduler="simple",
                         positive=["15", 0], negative=["15", 1], latent_image=["15", 2], denoise=1.0)],
 "17": ["TrimVideoLatent", dict(samples=["16", 0], trim_amount=["15", 3])],
 "18": ["VAEDecode", dict(samples=["17", 0], vae=["14", 0])],
 # Blend back: soft-edged mask (a little wider than the VACE mask), both scaled to the original size
 "22": ["ImageScale", dict(image=["18", 0], upscale_method="lanczos", width=OW, height=OH, crop="disabled")],
 "23": ["GrowMaskWithBlur", dict(mask=["5", 0], expand=16, incremental_expandrate=0.0, tapered_corners=True, flip_input=False,
                                 blur_radius=6.0, lerp_alpha=1.0, decay_factor=1.0)],
 "24": ["MaskToImage", dict(mask=["23", 0])],
 "25": ["ImageScale", dict(image=["24", 0], upscale_method="bilinear", width=OW, height=OH, crop="disabled")],
 "26": ["ImageToMask", dict(image=["25", 0], channel="red")],
 "27": ["ImageCompositeMasked", dict(destination=["21", 0], source=["22", 0], x=0, y=0, resize_source=False, mask=["26", 0])],
 "19": ["VHS_VideoCombine", dict(images=["27", 0], audio=["21", 2], frame_rate=16, loop_count=0, filename_prefix="swap/result",
                                 format="video/h264-mp4", pix_fmt="yuv420p", crf=17, save_metadata=False, trim_to_audio=False,
                                 pingpong=False, save_output=True)],
 "20": ["VHS_VideoCombine", dict(images=["8", 0], frame_rate=16, loop_count=0, filename_prefix="swap/mask_check", format="video/h264-mp4",
                                 pix_fmt="yuv420p", crf=23, save_metadata=False, trim_to_audio=False, pingpong=False, save_output=True)],
}
api = {k: {"class_type": c, "inputs": i, "_meta": {"title": c}} for k, (c, i) in wf.items()}
json.dump(api, open(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent / "object_swap_api.json", "w"),
          ensure_ascii=False, indent=1)
