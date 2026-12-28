# Builds object_swap_api.json: video + mask (SAM2 clicks) + reference image -> Wan2.1 VACE swap.
import json, sys, pathlib
W, H, FRAMES = 832, 480, 49  # ponytail: 480p/49 frames (~3s @16fps) fits 24 GB; raise for VACE 14B
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，"
       "多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走")
wf = {
 "1": ["VHS_LoadVideo", dict(video="test_video.mp4", force_rate=16, custom_width=W, custom_height=H, frame_load_cap=FRAMES,
                             skip_first_frames=0, select_every_nth=1, format="None")],
 "2": ["LoadImage", dict(image="test_object.png")],
 "3": ["PointsEditor", dict(points_store="{}", coordinates=json.dumps([{"x": W//2, "y": H//2}]), neg_coordinates="[]",
                            bbox_store="{}", bboxes="[]", bbox_format="xyxy", width=W, height=H, normalize=False, bg_image=["1", 0])],
 "4": ["DownloadAndLoadSAM2Model", dict(model="sam2.1_hiera_base_plus.safetensors", segmentor="video", device="mps", precision="fp32")],
 "5": ["Sam2Segmentation", dict(sam2_model=["4", 0], image=["1", 0], keep_model_loaded=False,
                                coordinates_positive=["3", 0], individual_objects=False)],  # ponytail: negative clicks unwired; SAM2 node crashes on an empty list
 "6": ["GrowMask", dict(mask=["5", 0], expand=12, tapered_corners=True)],
 "7": ["EmptyImage", dict(width=W, height=H, batch_size=1, color=0x808080)],
 "8": ["ImageCompositeMasked", dict(destination=["1", 0], source=["7", 0], x=0, y=0, resize_source=True, mask=["6", 0])],
 "9": ["UNETLoader", dict(unet_name="wan2.1_vace_1.3B_fp16.safetensors", weight_dtype="default")],
 "10": ["ModelSamplingSD3", dict(model=["9", 0], shift=8.0)],
 "11": ["CLIPLoaderGGUF", dict(clip_name="umt5-xxl-encoder-Q8_0.gguf", type="wan")],
 "12": ["CLIPTextEncode", dict(clip=["11", 0], text="DESCRIBE THE NEW OBJECT HERE, e.g. a red ceramic coffee mug on the table, natural lighting")],
 "13": ["CLIPTextEncode", dict(clip=["11", 0], text=NEG)],
 "14": ["VAELoader", dict(vae_name="wan_2.1_vae.safetensors")],
 "15": ["WanVaceToVideo", dict(positive=["12", 0], negative=["13", 0], vae=["14", 0], width=W, height=H, length=FRAMES, batch_size=1,
                               strength=1.0, control_video=["8", 0], control_masks=["6", 0], reference_image=["2", 0])],
 "16": ["KSampler", dict(model=["10", 0], seed=42, steps=20, cfg=6.0, sampler_name="uni_pc", scheduler="simple",
                         positive=["15", 0], negative=["15", 1], latent_image=["15", 2], denoise=1.0)],
 "17": ["TrimVideoLatent", dict(samples=["16", 0], trim_amount=["15", 3])],
 "18": ["VAEDecode", dict(samples=["17", 0], vae=["14", 0])],
 "19": ["VHS_VideoCombine", dict(images=["18", 0], frame_rate=16, loop_count=0, filename_prefix="swap/result", format="video/h264-mp4",
                                 pix_fmt="yuv420p", crf=19, save_metadata=True, trim_to_audio=False, pingpong=False, save_output=True)],
 "20": ["VHS_VideoCombine", dict(images=["8", 0], frame_rate=16, loop_count=0, filename_prefix="swap/mask_check", format="video/h264-mp4",
                                 pix_fmt="yuv420p", crf=19, save_metadata=False, trim_to_audio=False, pingpong=False, save_output=True)],
}
api = {k: {"class_type": c, "inputs": i, "_meta": {"title": c}} for k, (c, i) in wf.items()}
json.dump(api, open(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent / "object_swap_api.json", "w"), ensure_ascii=False, indent=1)
