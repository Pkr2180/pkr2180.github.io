Updated: 2027-01-02
## Plain-language summary
### Can high sensitivity hide a high false-positive rate?
Yes. PerioFM-Calib flagged 143 of 150 test images. Nearly half of those alerts were false positives.
### How was it tested?
The researchers split the DenPAR dataset by image ID. They used 700 periapical radiographs for training, 150 for validation and 150 for testing. The study defined severe radiographic bone loss as at least 33%. The model estimated bone loss from images. It did not assign a full clinical stage of periodontitis.
### What did it find?
Of 75 images that met the severe bone-loss threshold, the model detected 72 and missed 3 (96.0% sensitivity). Of 75 below the threshold, it correctly ruled out 4 and flagged 71 (5.3% specificity). Balanced accuracy was 50.7%.
### What are the limits?
Half the test images met the threshold, so the proportion of alerts that were correct may differ in other settings. The researchers did not test the model at an independent centre. They selected the model at epoch 60, before graph attention began at epoch 61. These results cannot establish whether graph attention helped.

This summary uses the published abstract. The 143 alerts are the sum of 72 true positives and 71 false positives.
