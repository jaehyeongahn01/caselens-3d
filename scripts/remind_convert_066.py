"""Convert downloaded ReMIND DICOM (MR via dcm2niix, SEG via pydicom) to NIfTI.
SEG frames are placed on the grid of the dcm2niix NIfTI of their reference MR series by physical position.
usage: python scripts/remind_convert.py ReMIND-013 ; edit NAMES for other patients"""
import sys, os, glob, json, subprocess, shutil
import numpy as np, pydicom, SimpleITK as sitk
pid = sys.argv[1]
D, N = f"data/ReMIND/dicom/{pid}", f"data/ReMIND/nifti/{pid}"
os.makedirs(N, exist_ok=True)
MR = {"Preop_MR_3D_SAG_T1_MP2RAGE": "preop_T1_MP2RAGE", "Preop_MR_3D_AX_T1_postcontrast": "preop_T1ce",
      "Preop_MR_3D_AX_T2_SPACE": "preop_T2", "Preop_MR_2D_AX_T2_FLAIR": "preop_FLAIR",
      "Intraop_MR_3D_SAG_T1_MP2RAGE": "intraop_T1_MP2RAGE", "Intraop_MR_3D_SAG_T2_FLAIR": "intraop_FLAIR",
      "Intraop_MR_2D_AX_T2_BLADE": "intraop_T2_BLADE"}
SEG = {"Preop_SEG_tumor_seg_-_MR_ref_3D_SAG_T1_MP2RAGE": ("preop_seg_tumor", "preop_T1_MP2RAGE"),
       "Preop_SEG_tumor_seg_-_MR_ref_3D_AX_T2_SPACE": ("preop_seg_tumor_T2ref", "preop_T2"),
       "Preop_SEG_cerebrum_seg_-_MR_ref_3D_AX_T1_postcontrast": ("preop_seg_cerebrum", "preop_T1ce"),
       "Preop_SEG_ventricles_seg_-_MR_ref_3D_AX_T1_postcontrast": ("preop_seg_ventricles", "preop_T1ce"),
       "Intraop_SEG_tumor_residual_seg_-_MR_ref_3D_SAG_T2_FLAIR": ("intraop_seg_tumor_residual", "intraop_FLAIR")}
for folder, name in MR.items():
    if os.path.exists(f"{N}/{name}.nii.gz"): continue
    subprocess.run([".venv/bin/dcm2niix", "-z", "y", "-b", "y", "-f", name, "-o", N, f"{D}/{folder}"], check=True)
labels = {}
for pre, (name, ref) in SEG.items():
    sf = glob.glob(f"{D}/{pre}/*.dcm")[0]
    ds = pydicom.dcmread(sf)
    refimg = sitk.ReadImage(f"{N}/{ref}.nii.gz")
    arr = ds.pixel_array
    if arr.ndim == 2: arr = arr[None]
    segs = {int(s.SegmentNumber): s.SegmentLabel for s in ds.SegmentSequence}
    sg = ds.SharedFunctionalGroupsSequence[0]
    iop = np.array(sg.PlaneOrientationSequence[0].ImageOrientationPatient, float)
    ps = [float(v) for v in sg.PixelMeasuresSequence[0].PixelSpacing]
    rowdir, coldir = iop[:3], iop[3:]; normal = np.cross(rowdir, coldir)
    pos = np.array([fg.PlanePositionSequence[0].ImagePositionPatient for fg in ds.PerFrameFunctionalGroupsSequence], float)
    sn = [int(fg.SegmentIdentificationSequence[0].ReferencedSegmentNumber) for fg in ds.PerFrameFunctionalGroupsSequence]
    order = np.argsort(pos @ normal)
    pos, arr, sn = pos[order], arr[order], np.array(sn)[order]
    dz = float(np.median(np.diff(pos @ normal))) if len(pos) > 1 else 1.0
    out = np.zeros(sitk.GetArrayFromImage(refimg).shape, np.uint8)
    for k in segs:  # one binary volume per segment, resampled onto the reference grid
        m = (arr > 0) & (sn == k)[:, None, None]
        simg = sitk.GetImageFromArray(m.astype(np.float32))
        simg.SetOrigin(pos[0].tolist()); simg.SetSpacing([ps[1], ps[0], dz])
        simg.SetDirection(np.column_stack([rowdir, coldir, normal]).flatten().tolist())
        r = sitk.Resample(simg, refimg, sitk.Transform(), sitk.sitkLinear, 0.0, sitk.sitkFloat32)
        out[sitk.GetArrayFromImage(r) >= 0.5] = k
    img = sitk.GetImageFromArray(out); img.CopyInformation(refimg)
    sitk.WriteImage(img, f"{N}/{name}.nii.gz")
    labels[name] = {"reference_image": f"{ref}.nii.gz", "labels": {str(k): v for k, v in segs.items()},
                    "voxel_counts": {str(k): int((out == k).sum()) for k in segs}}
    print(name, labels[name])
json.dump(labels, open(f"{N}/seg_labels.json", "w"), indent=2)
