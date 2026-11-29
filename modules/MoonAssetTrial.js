import { SurfaceAssetTrial } from './SurfaceAssetTrial.js';

export class MoonAssetTrial extends SurfaceAssetTrial {
    constructor(options) {
        super(options,{key:'moon',title:'Moon'});
    }

    get motionNote() { return 'Inspection view — lighting and camera motion are demonstrations, not a live lunar phase or orbital simulation.'; }
    get surfaceNote() { return 'A detail map adds fine surface shading; it does not change the Moon’s outline or cast shadows from small ridges. This view uses smaller working maps, while the full NASA source maps are retained in the project.'; }
}
