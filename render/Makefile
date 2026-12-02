VARIANT ?= cuda_ad_rgb
SAMPLES_PER_PIXEL ?= 2048

GDS_LAYERS = substrate nwell comp poly contact metal1 via1 metal2 via2 metal3 via3 metal4
GDS_FILE = ../gds/tt_um_oscillating_bones.gds
OBJ_FILES = $(foreach layer,$(GDS_LAYERS),../gds/tt_um_oscillating_bones.gds_$(layer).obj)
FINAL_IMAGE = oscillating_bones_${SAMPLES_PER_PIXEL}.png
SOCIAL_IMAGE = social_preview_${SAMPLES_PER_PIXEL}.png

all: $(FINAL_IMAGE)
.PHONY: all

# GitHub social preview size (2:1)
social: $(SOCIAL_IMAGE)
.PHONY: social

$(SOCIAL_IMAGE): $(OBJ_FILES)
	python ./render_3d.py -v $(VARIANT) -s $(SAMPLES_PER_PIXEL) -width 1280 -height 640 -o $(SOCIAL_IMAGE)

$(FINAL_IMAGE): $(OBJ_FILES)
	python ./render_3d.py -v $(VARIANT) -s $(SAMPLES_PER_PIXEL) -o $(FINAL_IMAGE)

$(OBJ_FILES): ../gds/tt_um_oscillating_bones.gds
	python gds2obj.py $<

clean:
	rm -f $(OBJ_FILES) $(FINAL_IMAGE) $(SOCIAL_IMAGE)
.PHONY: clean

