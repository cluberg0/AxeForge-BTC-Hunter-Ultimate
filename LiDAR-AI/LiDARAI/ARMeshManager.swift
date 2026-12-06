import ARKit
import RealityKit
import ModelIO
import SwiftUI
import Combine
import AVFoundation
import CoreVideo
import simd
import CoreImage
import UIKit
import CoreMotion

private struct DepthSample {
    let point: SIMD3<Float>
    let depth: Float
}
private struct Voxel: Hashable {
    let x: Int32, y: Int32, z: Int32
    init(_ p: SIMD3<Float>, step: Float) {
        x=Int32(floor(p.x/step)); y=Int32(floor(p.y/step)); z=Int32(floor(p.z/step))
    }
}
private struct TriKey: Hashable {
    let a: Int, b: Int, c: Int
    init(_ a: Int,_ b: Int,_ c: Int) { let s=[a,b,c].sorted(); self.a=s[0]; self.b=s[1]; self.c=s[2] }
}
private struct DepthFusion {
    var mesh=ScanMesh()
    var lookup=[Voxel:Int]()
    var faces=Set<TriKey>()
    var weights=[Int]()
    let spacing:Float
    init(spacing: Float) { self.spacing=spacing }
    mutating func index(_ p: SIMD3<Float>, normal: SIMD3<Float>) -> Int? {
        let key=Voxel(p,step:spacing)
        if let i=lookup[key] {
            let w=Float(min(weights[i],24))
            mesh.vertices[i]=(mesh.vertices[i]*w+p)/(w+1)
            mesh.normals[i]=MeshProcessor.normalized(mesh.normals[i]*w+normal)
            weights[i]=min(weights[i]+1,24)
            return i
        }
        guard mesh.vertices.count<85000 else { return nil }
        let i=mesh.vertices.count; lookup[key]=i
        mesh.vertices.append(p); mesh.normals.append(normal); weights.append(1); return i
    }
    mutating func add(_ a: DepthSample,_ b: DepthSample,_ c: DepthSample,label: UInt8) -> Bool {
        guard mesh.faces.count<160000 else { return false }
        let z=min(a.depth,min(b.depth,c.depth))
        let maxDepthJump=max(0.018,z*0.035)
        guard max(abs(a.depth-b.depth),max(abs(a.depth-c.depth),abs(b.depth-c.depth)))<maxDepthJump else { return false }
        let p=a.point,q=b.point,r=c.point
        let longest=max(simd_distance(p,q),max(simd_distance(q,r),simd_distance(r,p)))
        guard longest<max(0.025,z*0.05) else {return false}
        let cross=simd_cross(q-p,r-p)
        guard simd_length_squared(cross)>1e-12 else {return false}
        let normal=simd_normalize(cross)
        guard let i=index(p,normal:normal),let j=index(q,normal:normal),let k=index(r,normal:normal), i != j, j != k, i != k else {return false}
        if faces.insert(TriKey(i,j,k)).inserted { mesh.faces.append(Triangle(a:i,b:j,c:k,classification:label)) }
        return true
    }
    func snapshot() -> ScanMesh {
        var m=mesh
        m.faces=m.faces.filter { f in simd_length_squared(simd_cross(m.vertices[f.b]-m.vertices[f.a],m.vertices[f.c]-m.vertices[f.a]))>1e-12 }
        return m.compact()
    }
}

final class ARMeshManager: NSObject, ObservableObject, ARSessionDelegate {
    @Published private(set) var running=false
    @Published private(set) var faceCount=0
    @Published private(set) var vertexCount=0
    @Published private(set) var tracking="Камера не запущена"
    @Published private(set) var error: String?
    @Published private(set) var hasBox=false
    @Published private(set) var sectors=Array(repeating:false,count:24)
    @Published private(set) var depthDistance:Float?
    @Published private(set) var frameTriangles=0
    @Published private(set) var captureFrames=0
    @Published private(set) var hint="Запустите камеру и наведите прицел на объект."
    @Published var part = "Передний бампер"
    @Published var mode: PassoScanMode = .object
    @Published var objectName = ""
    @Published var autoPhotos=false
    private var lastAutoPhotoTime:TimeInterval = -10
    private var lastAutoPhotoPosition:SIMD3<Float>?
    @Published private(set) var tableY: Float?
    @Published var objectPreset = true
    @Published var objectWidth = 0.20
    @Published var objectDepth = 0.20
    @Published var objectHeight = 0.25
    var detail: Bool { mode != .overview }
    private var tabletopCrop: TabletopCrop?
    @Published private(set) var photoBusy = false
    @Published private(set) var relativeHeightCM: Int?
    @Published private(set) var motionWarning=false
    @Published private(set) var features: [ScanFeature] = []
    @Published var boxSize: Double=1.20
    @Published var distance: Double=0.65
    @Published var autoDepth=true
    @Published var omitRoom=true
    @Published var showOverlay=true
    @Published private(set) var screenDots:[CGPoint]=[]
    var coverage:Int { Int((Double(sectors.filter{$0}.count)/24.0*100).rounded()) }
    let supported=ARWorldTrackingConfiguration.supportsSceneReconstruction(.meshWithClassification) && ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth)
    weak var view: ARView?
    private var region: Bounds?
    private var photos: [CapturePhoto] = []
    private var captureGeneration = UUID()
    private let photoContext = CIContext()
    private let motion=CMMotionManager()
    private var skippedMotionFrames=0
    private var cameraHeightRange: ClosedRange<Float>?
    private var previousDirection: SIMD3<Float>?
    private var highResFormat = false
    private var outline: AnchorEntity?
    private var fusion=DepthFusion(spacing:0.006)
    private var sectorHits=Array(repeating:0,count:24)
    private var sectorLastPosition=[Int:SIMD3<Float>]()
    private var lastTime: TimeInterval=0
    private var lastRender: TimeInterval=0
    private var lastClassify: TimeInterval = -100
    private var lastPose: SIMD3<Float>?
    private var labels=[Voxel:UInt8]()
    private var initialized=false
    private var resumeAfterInterruption=false
    private(set) var modelMesh: MDLMesh?

    func attach(_ ar: ARView) {
        guard view !== ar else { return }
        view=ar
        ar.automaticallyConfigureSession=false
        ar.session.delegate=self; ar.session.delegateQueue = .main
        ar.renderOptions.insert(.disableMotionBlur)
        ar.environment.sceneUnderstanding.options.remove(.occlusion)
        DispatchQueue.main.async { [weak self] in self?.start() }
    }
    private func configuration() -> ARWorldTrackingConfiguration {
        let c=ARWorldTrackingConfiguration()
        c.sceneReconstruction = .meshWithClassification
        c.frameSemantics.insert(.sceneDepth)
        c.worldAlignment = .gravity
        let format = ARWorldTrackingConfiguration.recommendedVideoFormatForHighResolutionFrameCapturing
        if let format = format { c.videoFormat = format }
        highResFormat = format != nil
        return c
    }
    func start() {
        guard supported, let ar=view else { error="Нужен iPhone / iPad с LiDAR и sceneDepth."; return }
        switch AVCaptureDevice.authorizationStatus(for:.video) {
        case .authorized: break
        case .notDetermined:
            AVCaptureDevice.requestAccess(for:.video) { [weak self] granted in
                DispatchQueue.main.async { if granted { self?.start() } else { self?.error="Разрешите камеру в Настройках." } }
            }; return
        default: error="Разрешите камеру в Настройках."; return
        }
        error=nil; running=true; lastPose=nil
        if motion.isDeviceMotionAvailable && !motion.isDeviceMotionActive {
            motion.deviceMotionUpdateInterval=1.0/40.0
            motion.startDeviceMotionUpdates()
        }
        if initialized { ar.session.run(configuration()) }
        else { initialized=true; ar.session.run(configuration(),options:[.resetTracking,.removeExistingAnchors]) }
        hint=hasBox ? "Медленно обходите объект вокруг." : "Наведите прицел на середину объекта и нажмите «Сканировать объект»."
    }
    func pause() { running=false; view?.session.pause(); motion.stopDeviceMotionUpdates(); motionWarning=false; tracking="Пауза" }
    private func clearCapture() {
        region=nil; tabletopCrop=nil; tableY=nil; hasBox=false; outline?.removeFromParent(); outline=nil
        screenDots.removeAll()
        fusion=DepthFusion(spacing:detail ? 0.003 : 0.007)
        previousDirection=nil;lastAutoPhotoTime = -10;lastAutoPhotoPosition=nil; skippedMotionFrames=0; cameraHeightRange=nil; relativeHeightCM=nil; motionWarning=false
        photoBusy=false; captureGeneration=UUID(); photos.removeAll(); features.removeAll()
        labels.removeAll(); sectors=Array(repeating:false,count:24)
        sectorHits=Array(repeating:0,count:24); sectorLastPosition.removeAll()
        faceCount=0; vertexCount=0; frameTriangles=0; captureFrames=0
        lastPose=nil; lastTime=0; lastRender=0; lastClassify = -100; modelMesh=nil
    }
    func reset() {
        pause(); initialized=false; clearCapture(); error=nil; depthDistance=nil
        start()
    }
    private static func cameraPosition(_ frame:ARFrame)->SIMD3<Float> {
        let t=frame.camera.transform.columns.3; return SIMD3(t.x,t.y,t.z)
    }
    private static func centerDepth(_ frame:ARFrame)->Float? {
        guard let d=frame.sceneDepth else {return nil}
        let b=d.depthMap
        CVPixelBufferLockBaseAddress(b,.readOnly); defer {CVPixelBufferUnlockBaseAddress(b,.readOnly)}
        guard let base=CVPixelBufferGetBaseAddress(b) else {return nil}
        let w=CVPixelBufferGetWidth(b), h=CVPixelBufferGetHeight(b), stride=CVPixelBufferGetBytesPerRow(b)/MemoryLayout<Float>.stride
        let ptr=base.assumingMemoryBound(to:Float.self)
        guard w>10,h>10 else {return nil}
        var values=[Float]()
        for y in (h/2-3)...(h/2+3) {for x in (w/2-3)...(w/2+3) {
            let z=ptr[y*stride+x]; if z.isFinite,z>=0.15,z<=2.0 { values.append(z) }
        }}
        guard values.count>=12 else {return nil}; values.sort(); return values[values.count/2]
    }
    private static func viewCenter(_ frame:ARFrame, depth:Float)->SIMD3<Float> {
        let k=frame.camera.intrinsics, r=frame.camera.imageResolution
        let x=(Float(r.width)/2-k.columns.2.x)*depth/k.columns.0.x
        let y = -(Float(r.height)/2-k.columns.2.y)*depth/k.columns.1.y
        let p=frame.camera.transform*SIMD4(x,y,-depth,1)
        return SIMD3(p.x,p.y,p.z)
    }
    func clearTable() { tableY=nil; error=nil }
    func beginTabletop() {
        guard running,let frame=view?.session.currentFrame else {error="Запустите камеру.";return}
        guard case .normal=frame.camera.trackingState,let depth=Self.centerDepth(frame) else {
            error="Дождитесь трекинга и наведитесь на хорошо освещённое место.";return
        }
        let d=Self.viewCenter(frame,depth:depth)
        guard let floor=tableY else {
            tableY=d.y;error=nil
            hint="Стол отмечен. Теперь наведись на середину передней стенки предмета, не сверху."
            return
        }
        let width=Float(objectPreset ? 0.123 : objectWidth)
        let frontBack=Float(objectPreset ? 0.099 : objectDepth)
        let height=Float(objectPreset ? 0.199 : objectHeight)
        guard d.y-floor>0.025,d.y-floor<height+0.045 else {
            error="Прицел не попал в предмет. Наведись на середину боковой стенки либо отметь стол заново.";return
        }
        let t=frame.camera.transform.columns.2
        let f=SIMD3<Float>(-t.x,0,-t.z)
        guard MeshProcessor.length2(f)>0.25 else { error="Снимай сбоку, а не строго сверху.";return }
        let crop=TabletopCrop(surface:d,forward:f,tableY:floor,width:width,depth:frontBack,height:height)
        clearCapture()
        tabletopCrop=crop;tableY=floor
        let b=crop.bounds
        region=b;hasBox=true;error=nil
        drawBox(center:b.center,size:b.size)
        hint="Обойди предмет. Точки у столешницы и вне рамки отсекаются."
        refresh(frame,force:true)
    }
    func setBox() {
        guard running,let frame=view?.session.currentFrame else {error="Запустите камеру.";return}
        guard case .normal=frame.camera.trackingState else {error="Дождитесь стабилизации трекинга.";return}
        let t=frame.camera.transform
        let origin=Self.cameraPosition(frame)
        let forward = -SIMD3(t.columns.2.x,t.columns.2.y,t.columns.2.z)
        let cropFloor=tableY
        if mode == .object {
            guard let depth=Self.centerDepth(frame) else {error="Не вижу глубину в центре рамки. Наведи крестик на переднюю сторону предмета.";return}
            beginObject(frame,depth:depth,floor:cropFloor,forward:forward)
            return
        }
        let z:Float
        if autoDepth {
            guard let d=Self.centerDepth(frame) else {error="LiDAR не видит поверхность. Подойдите на 20–100 см, наведитесь и попробуйте снова.";return}
            z=d+min(Float(boxSize)*0.09,0.12)
        } else { z=Float(distance) }
        clearCapture()
        let center=origin+forward*z
        let half=detail ? SIMD3<Float>(repeating:Float(boxSize)/2) : SIMD3<Float>(Float(boxSize)/2,0.55,Float(boxSize)/2)
        region=Bounds(min:center-half,max:center+half); hasBox=true; error=nil
        drawBox(center:center,size:half*2)
        hint="Обходите объект по кругу, затем снимите его сверху."
        refresh(frame,force:true)
    }
    private func beginObject(_ frame:ARFrame,depth:Float,floor:Float?,forward:SIMD3<Float>) {
        let surface=Self.viewCenter(frame,depth:depth)
        let sensed=Self.seedBounds(frame,depth:depth,floor:floor)
        let size=sensed?.size ?? SIMD3<Float>(repeating:max(0.12,min(0.42,depth*0.40)))
        let width=max(0.11,min(0.95,max(size.x,size.z)))
        let height=max(0.11,min(1.20,size.y))
        let horizontal=MeshProcessor.normalized(SIMD3<Float>(forward.x,0,forward.z))
        let center=sensed?.center ?? surface
        let mid=SIMD3<Float>(center.x,surface.y,center.z)
        clearCapture()
        if let floor=floor {
            let h=max(height,min(1.2,center.y-floor+height/2))
            let crop=TabletopCrop(surface:mid,forward:horizontal,tableY:floor,width:width+0.05,depth:width+0.03,height:h+0.04)
            tabletopCrop=crop;tableY=floor;region=crop.bounds
        } else {
            let aim=simd_length(horizontal)>0.5 ? horizontal : forward
            let shift=aim*min(0.13,width*0.34)
            let center=center+shift
            let half=SIMD3<Float>(width*0.78+0.035,height*0.64+0.035,width*0.78+0.035)
            region=Bounds(min:center-half,max:center+half)
        }
        guard let b=region else{return}
        hasBox=true;error=nil
        drawBox(center:b.center,size:b.size)
        hint="Медленно меняй ракурс. Зелёные точки показывают уже снятое."
        refresh(frame,force:true)
    }
    func markObjectSupport() {
        guard running,let frame=view?.session.currentFrame,let depth=Self.centerDepth(frame),
              case .normal=frame.camera.trackingState else {error="Наведи крестик на свободную поверхность рядом с предметом.";return}
        tableY=Self.viewCenter(frame,depth:depth).y
        hint="Опора отмечена. Теперь наведи рамку на предмет."
        error=nil
    }
    private static func seedBounds(_ frame:ARFrame,depth:Float,floor:Float?)->Bounds? {
        guard let map=frame.sceneDepth?.depthMap,
              CVPixelBufferGetPixelFormatType(map)==kCVPixelFormatType_DepthFloat32 else{return nil}
        CVPixelBufferLockBaseAddress(map,.readOnly)
        defer {CVPixelBufferUnlockBaseAddress(map,.readOnly)}
        guard let p=CVPixelBufferGetBaseAddress(map)?.assumingMemoryBound(to:Float.self) else{return nil}
        let w=CVPixelBufferGetWidth(map),h=CVPixelBufferGetHeight(map),stride=CVPixelBufferGetBytesPerRow(map)/4
        guard w>4,h>4 else{return nil}
        let k=frame.camera.intrinsics,r=frame.camera.imageResolution,t=frame.camera.transform
        let sx=Float(w)/Float(r.width),sy=Float(h)/Float(r.height)
        let fx=k.columns.0.x*sx,fy=k.columns.1.y*sy,cx=k.columns.2.x*sx,cy=k.columns.2.y*sy
        guard fx>0,fy>0 else{return nil}
        var data=Array(repeating:Float.nan,count:w*h)
        let x0=w/4,x1=w-x0,y0=h/6,y1=h-y0
        for y in y0..<y1 {for x in x0..<x1 {
            let z=p[y*stride+x]
            if let floor=floor,z.isFinite,z>0 {
                let q=t*SIMD4((Float(x)-cx)*z/fx,-(Float(y)-cy)*z/fy,-z,1)
                if q.y<=floor+0.012 {continue}
            }
            data[y*w+x]=z
        }}
        let selected=MeshProcessor.seedRegion(data,width:w,height:h,x:w/2,y:h/2,depth:depth)
        guard selected.count>=24 else{return nil}
        var points=[SIMD3<Float>]()
        for i in selected {
            let x=i%w,y=i/w,z=data[i]
            let q=t*SIMD4((Float(x)-cx)*z/fx,-(Float(y)-cy)*z/fy,-z,1)
            points.append(SIMD3(q.x,q.y,q.z))
        }
        var lo=SIMD3<Float>.zero,hi=SIMD3<Float>.zero
        for axis in 0..<3 {
            let ordered=points.map{$0[axis]}.sorted()
            lo[axis]=ordered[ordered.count*3/100];hi[axis]=ordered[ordered.count*97/100]
        }
        return Bounds(min:lo,max:hi)
    }
    private func drawBox(center: SIMD3<Float>,size:SIMD3<Float>) {
        guard let ar=view else {return}
        let anchor=AnchorEntity(world:center),h=size/2, thickness:Float=0.0018
        let mat=UnlitMaterial(color:.white)
        for axis in 0..<3 {for a in [-h[(axis+1)%3],h[(axis+1)%3]] {for b in [-h[(axis+2)%3],h[(axis+2)%3]] {
            var dims=SIMD3<Float>(repeating:thickness); dims[axis]=size[axis]
            var p=SIMD3<Float>.zero; p[(axis+1)%3]=a; p[(axis+2)%3]=b
            let e=ModelEntity(mesh:.generateBox(size:dims),materials:[mat]);e.position=p;anchor.addChild(e)
        }}}
        ar.scene.addAnchor(anchor); outline=anchor
    }
    func session(_ session:ARSession,didUpdate frame:ARFrame) {
        guard running else{return}
        if hasBox && showOverlay && frame.timestamp-lastRender>=0.12 {
            lastRender=frame.timestamp
            if case .normal=frame.camera.trackingState {projectVisibleCoverage(frame)}
            else {screenDots=[]}
        }
        guard frame.timestamp-lastTime>0.35 else {return}
        lastTime=frame.timestamp
        depthDistance=Self.centerDepth(frame)
        switch frame.camera.trackingState {
        case .normal: tracking="Трекинг OK"
        case .notAvailable: tracking="Нет трекинга";return
        case .limited: tracking="Двигайтесь медленнее";return
        }
        guard hasBox,let region=region else {return}
        let cm=(Self.cameraPosition(frame).y-region.center.y)*100
        relativeHeightCM=Int(cm.rounded())
        let range=cameraHeightRange ?? (cm...cm)
        cameraHeightRange=min(range.lowerBound,cm)...max(range.upperBound,cm)
        if let imu=motion.deviceMotion {
            let g=imu.rotationRate, a=imu.userAcceleration
            let gyro=g.x*g.x+g.y*g.y+g.z*g.z
            let shake=a.x*a.x+a.y*a.y+a.z*a.z
            motionWarning=gyro>0.85*0.85 || shake>0.38*0.38
            if motionWarning {
                skippedMotionFrames+=1;hint="Двигайте телефон медленнее: быстрый кадр пропущен."
                return
            }
        }
        refresh(frame,force:false)
    }
    func session(_ session:ARSession,didFailWithError error: Error) {self.error=error.localizedDescription;pause()}
    func sessionWasInterrupted(_ session:ARSession) {resumeAfterInterruption=running; running=false; tracking="Прервано"}
    func sessionInterruptionEnded(_ session:ARSession) {if resumeAfterInterruption {start()};resumeAfterInterruption=false}
    private func updateLabels(_ frame:ARFrame,box:Bounds) {
        var next=[Voxel:UInt8]()
        for case let anchor as ARMeshAnchor in frame.anchors {
            let m=Self.extract(anchor)
            for f in m.faces where f.classification != 0 {
                let p=(m.vertices[f.a]+m.vertices[f.b]+m.vertices[f.c])/3
                if box.contains(p) {next[Voxel(p,step:0.035)]=f.classification}
            }
        }
        labels=next
    }
    private func refresh(_ frame:ARFrame,force:Bool) {
        guard let box=region,let depth=frame.sceneDepth else {hint="Нет карты глубины LiDAR.";return}
        let position=Self.cameraPosition(frame)
        let cameraZ=frame.camera.transform.columns.2
        let direction=SIMD3(cameraZ.x,cameraZ.y,cameraZ.z)
        if !force,let p=lastPose,let old=previousDirection,
           simd_distance(p,position)<(detail ? 0.010 : 0.018),simd_dot(old,direction)>0.997 {return}
        if frame.timestamp-lastClassify>1.5 {updateLabels(frame,box:box);lastClassify=frame.timestamp}
        let buffer=depth.depthMap,conf=depth.confidenceMap
        CVPixelBufferLockBaseAddress(buffer,.readOnly)
        if let conf=conf {CVPixelBufferLockBaseAddress(conf,.readOnly)}
        defer { CVPixelBufferUnlockBaseAddress(buffer,.readOnly);if let conf=conf {CVPixelBufferUnlockBaseAddress(conf,.readOnly)} }
        guard let base=CVPixelBufferGetBaseAddress(buffer),CVPixelBufferGetPixelFormatType(buffer)==kCVPixelFormatType_DepthFloat32 else {hint="Неподдерживаемая карта глубины.";return}
        let w=CVPixelBufferGetWidth(buffer),h=CVPixelBufferGetHeight(buffer),stride=CVPixelBufferGetBytesPerRow(buffer)/4
        guard w>3,h>3 else {return}
        let ptr=base.assumingMemoryBound(to:Float.self)
        let confidence=conf.flatMap{CVPixelBufferGetBaseAddress($0)?.assumingMemoryBound(to:UInt8.self)}
        let cs=conf.map{CVPixelBufferGetBytesPerRow($0)} ?? 0
        let cw=conf.map{CVPixelBufferGetWidth($0)} ?? 0, ch=conf.map{CVPixelBufferGetHeight($0)} ?? 0
        let K=frame.camera.intrinsics, res=frame.camera.imageResolution
        let sx=Float(w)/Float(res.width),sy=Float(h)/Float(res.height)
        let fx=K.columns.0.x*sx,fy=K.columns.1.y*sy,cx=K.columns.2.x*sx,cy=K.columns.2.y*sy
        let t=frame.camera.transform
        let step=detail ? 1 : 2, cols=(w-1)/step+1,rows=(h-1)/step+1
        var samples=Array<DepthSample?>(repeating:nil,count:cols*rows)
        for j in 0..<rows {for i in 0..<cols {
            let x=i*step,y=j*step,z=ptr[y*stride+x]
            guard z.isFinite,z>=0.15,z<=2.0 else {continue}
            if let c=confidence,cw==w,ch==h,c[y*cs+x]<1 {continue}
            let camera=SIMD4((Float(x)-cx)*z/fx,-(Float(y)-cy)*z/fy,-z,1)
            let q=t*camera,p=SIMD3(q.x,q.y,q.z)
            if box.contains(p), tabletopCrop?.contains(p) ?? true {samples[j*cols+i]=DepthSample(point:p,depth:z)}
        }}
        var accepted=0
        func label(_ a:DepthSample,_ b:DepthSample,_ c:DepthSample)->UInt8 {
            labels[Voxel((a.point+b.point+c.point)/3,step:0.035)] ?? 0
        }
        func triangle(_ i:Int,_ j:Int,_ k:Int) {
            guard let a=samples[i],let b=samples[j],let c=samples[k] else {return}
            let l=label(a,b,c)
            if omitRoom && [UInt8(1),2,3].contains(l) {return}
            if fusion.add(a,b,c,label:l) {accepted+=1}
        }
        for y in 0..<(rows-1) {for x in 0..<(cols-1) {
            let a=y*cols+x,b=a+1,c=a+cols,d=c+1
            triangle(a,c,b);triangle(b,c,d)
        }}
        frameTriangles=accepted;faceCount=fusion.mesh.faces.count;vertexCount=fusion.mesh.vertices.count
        if accepted>=20 {
            lastPose=position; previousDirection=direction; captureFrames+=1
            updateCoverage(position,center:box.center)
            if autoPhotos, features.count<6, !photoBusy, frame.timestamp-lastAutoPhotoTime>2.0,
               lastAutoPhotoPosition.map({simd_distance($0,position)>0.14}) ?? true {
                lastAutoPhotoPosition=position; lastAutoPhotoTime=frame.timestamp
                DispatchQueue.main.async {[weak self] in self?.captureFeature()}
            }
            hint=coverage>=85 ? "Проверь места без точек с другого угла." : "Зелёные точки — уже снятая поверхность."
        } else { hint="Мало глубины в рамке. Подойдите ближе или измените угол." }
        if fusion.mesh.faces.count>=160000 || fusion.mesh.vertices.count>=85000 { hint="Лимит памяти скана достигнут. Завершите скан." }

    }
    private func updateCoverage(_ p:SIMD3<Float>,center:SIMD3<Float>) {
        let v=p-center,flat=sqrt(v.x*v.x+v.z*v.z)
        guard simd_length(v)>0.12,flat>0.08 else {return}
        var angle=atan2(v.z,v.x);if angle<0 {angle+=2*Float.pi}
        let az=min(11,Int(angle/(2*Float.pi)*12))
        let elev=atan2(v.y,flat)
        guard elev > -Float.pi/6 else {return}
        let index=az+(elev>Float.pi/7 ? 12:0)
        if let prev=sectorLastPosition[index],simd_distance(prev,p)<0.015 {return}
        sectorLastPosition[index]=p;sectorHits[index]+=1
        if sectorHits[index]>=2 && !sectors[index] {var s=sectors;s[index]=true;sectors=s}
    }
    private func projectVisibleCoverage(_ frame:ARFrame) {
        guard let ar=view, ar.bounds.width>0,ar.bounds.height>0,
              let map=frame.sceneDepth?.depthMap, !fusion.mesh.vertices.isEmpty,
              CVPixelBufferGetPixelFormatType(map)==kCVPixelFormatType_DepthFloat32
        else {screenDots=[];return}
        CVPixelBufferLockBaseAddress(map,.readOnly)
        defer {CVPixelBufferUnlockBaseAddress(map,.readOnly)}
        guard let p=CVPixelBufferGetBaseAddress(map)?.assumingMemoryBound(to:Float.self) else {screenDots=[];return}
        let w=CVPixelBufferGetWidth(map),h=CVPixelBufferGetHeight(map), stride=CVPixelBufferGetBytesPerRow(map)/4
        let k=frame.camera.intrinsics, res=frame.camera.imageResolution
        guard res.width>0,res.height>0 else {screenDots=[];return}
        let sx=Float(w)/Float(res.width),sy=Float(h)/Float(res.height)
        let cam=simd_inverse(frame.camera.transform)
        let transform=frame.displayTransform(for:ar.window?.windowScene?.interfaceOrientation ?? .portrait,viewportSize:ar.bounds.size)
        let vertices=fusion.mesh.vertices, step=max(1,vertices.count/3600)
        var occupied=Set<Int>(), newDots=[CGPoint]()
        for i in Swift.stride(from:0,to:vertices.count,by:step) {
            let v=vertices[i], c=cam*SIMD4(v.x,v.y,v.z,1), z = -c.z
            guard z.isFinite,z>0.10,z<2.1 else {continue}
            let x=(k.columns.0.x*c.x/z+k.columns.2.x)*sx
            let y=(k.columns.2.y-k.columns.1.y*c.y/z)*sy
            guard x>=0,y>=0,x<Float(w),y<Float(h) else{continue}
            let visible=p[Int(y)*stride+Int(x)]
            guard MeshProcessor.visibleDepth(saved:z,live:visible) else {continue}
            let q=CGPoint(x:CGFloat(x)/CGFloat(w),y:CGFloat(y)/CGFloat(h)).applying(transform)
            guard q.x>=0,q.x<1,q.y>=0,q.y<1 else{continue}
            let key=Int(q.y*ar.bounds.height/14)*4096+Int(q.x*ar.bounds.width/14)
            if occupied.insert(key).inserted {newDots.append(q)}
        }
        screenDots=newDots
    }
    func captureFeature() {
        guard running, hasBox, !motionWarning, !photoBusy, let ar=view, let frame=ar.session.currentFrame else { return }
        guard features.count<6 else { error="До 6 фото на одну зону. Завершите этот скан и начните следующую зону.";return }
        guard case .normal=frame.camera.trackingState else { error="Дождитесь стабильного трекинга перед фото.";return }
        let token=captureGeneration
        let point=Self.centerDepth(frame).map { d -> [Float] in
            let k=frame.camera.intrinsics, r=frame.camera.imageResolution
            let x=(Float(r.width)/2-k.columns.2.x)*d/k.columns.0.x
            let y = -(Float(r.height)/2-k.columns.2.y)*d/k.columns.1.y
            let p=frame.camera.transform*SIMD4(x,y,-d,1)
            return [p.x*1000,p.y*1000,p.z*1000]
        }
        error=nil;photoBusy=true
        if highResFormat {
            ar.session.captureHighResolutionFrame { [weak self] hi, _ in
                DispatchQueue.main.async {
                    guard let self=self, self.captureGeneration==token else {return}
                    self.storePhoto(hi ?? frame,point:point,highRes:hi != nil)
                }
            }
        } else {storePhoto(frame,point:point,highRes:false)}
    }
    private func storePhoto(_ frame:ARFrame,point:[Float]?,highRes:Bool) {
        defer {photoBusy=false}
        let source=CIImage(cvPixelBuffer:frame.capturedImage)
        func jpeg(cap:Int,maxSide:CGFloat) -> (Data,[Int])? {
            let wide=max(source.extent.width,source.extent.height)
            var scale=min(1,maxSide/wide)
            for _ in 0..<7 {
                let resized=source.transformed(by:CGAffineTransform(scaleX:scale,y:scale))
                if let cg=photoContext.createCGImage(resized,from:resized.extent.integral) {
                    for q:CGFloat in [0.89,0.73,0.57,0.42] {
                        if let data=UIImage(cgImage:cg).jpegData(compressionQuality:q),data.count<=cap {
                            return (data,[cg.width,cg.height])
                        }
                    }
                }
                scale *= 0.73
            }
            return nil
        }
        guard let compact=jpeg(cap:210_000,maxSide:1800) else {error="Не удалось сохранить фото.";return}
        let full=jpeg(cap:3_000_000,maxSide:max(source.extent.width,source.extent.height))
        let filename="detail-\(features.count+1).jpg"
        let t=frame.camera.transform.columns,k=frame.camera.intrinsics.columns,res=frame.camera.imageResolution
        let matrix:[Float]=[t.0.x,t.0.y,t.0.z,t.0.w,t.1.x,t.1.y,t.1.z,t.1.w,t.2.x,t.2.y,t.2.z,t.2.w,t.3.x,t.3.y,t.3.z,t.3.w]
        let intrinsics:[Float]=[k.0.x,k.0.y,k.0.z,k.1.x,k.1.y,k.1.z,k.2.x,k.2.y,k.2.z]
        photos.append(CapturePhoto(name:filename,compactJPEG:compact.0,fullJPEG:full?.0))
        features.append(ScanFeature(id:UUID(),label:"Точка \(features.count+1)",kind:"Отверстие",measuredMM:nil,notes:"",
                         pointApproxMM:point,photo:filename,photoPixels:compact.1,
                         cameraImageResolution:[Int(res.width),Int(res.height)],cameraIntrinsicsColumns:intrinsics,
                         cameraToWorldColumnsMeters:matrix,highResolutionCapture:highRes))
    }
    func finish()->PassoCapture? {
        let raw=fusion.snapshot()
        guard !photoBusy,let bounds=raw.bounds,!raw.faces.isEmpty else {error="Дождитесь сетки и завершения кадра.";return nil}
        pause()
        let p=bounds.center*1000
        let aligned=features.map { f -> ScanFeature in
            let q=f.pointApproxMM.map { [$0[0]-p.x,$0[1]-p.y,$0[2]-p.z] }
            return ScanFeature(id:f.id,label:f.label,kind:f.kind,measuredMM:f.measuredMM,notes:f.notes,
                               pointApproxMM:q,photo:f.photo,photoPixels:f.photoPixels,cameraImageResolution:f.cameraImageResolution,
                               cameraIntrinsicsColumns:f.cameraIntrinsicsColumns,cameraToWorldColumnsMeters:f.cameraToWorldColumnsMeters,
                               highResolutionCapture:f.highResolutionCapture)
        }
        let supplied=objectName.trimmingCharacters(in:.whitespacesAndNewlines)
        let name = mode == .object ? (supplied.isEmpty ? "Предмет" : supplied) :
            (mode == .tabletop ? "Предмет на опоре" : part)
        return PassoCapture(mesh:raw.centeredMM(),originMM:[p.x,p.y,p.z],part:name,
                            mode:mode.rawValue,frames:captureFrames,skippedMotionFrames:skippedMotionFrames,
                            cameraHeightRangeCM:cameraHeightRange.map{[$0.lowerBound,$0.upperBound]},
                            features:aligned,photos:photos)
    }
    private static func vector(_ source: ARGeometrySource,_ i:Int) -> SIMD3<Float> {
        let p=source.buffer.contents().advanced(by:source.offset+i*source.stride)
        return SIMD3(p.load(as:Float.self),p.load(fromByteOffset:4,as:Float.self),p.load(fromByteOffset:8,as:Float.self))
    }
    private static func extract(_ anchor: ARMeshAnchor) -> ScanMesh {
        let g=anchor.geometry, t=anchor.transform
        var m=ScanMesh(); m.vertices.reserveCapacity(g.vertices.count); m.normals.reserveCapacity(g.vertices.count)
        for i in 0..<g.vertices.count {
            let p=vector(g.vertices,i), w=t*SIMD4(p.x,p.y,p.z,1)
            m.vertices.append(SIMD3(w.x,w.y,w.z))
            if i<g.normals.count { let n=vector(g.normals,i), q=t*SIMD4(n.x,n.y,n.z,0); m.normals.append(MeshProcessor.normalized(SIMD3(q.x,q.y,q.z))) } else { m.normals.append(.zero) }
        }
        let f=g.faces; guard f.indexCountPerPrimitive==3 else {return m}
        let ptr=f.buffer.contents()
        func index(_ i:Int) -> Int {
            let p=ptr.advanced(by:i*f.bytesPerIndex)
            switch f.bytesPerIndex { case 2:return Int(p.load(as:UInt16.self)); case 4:return Int(p.load(as:UInt32.self)); default:return -1 }
        }
        let c=g.classification
        for i in 0..<f.count {
            let a=index(i*3),b=index(i*3+1),d=index(i*3+2)
            guard [a,b,d].allSatisfy({$0>=0 && $0<m.vertices.count}), a != b, b != d, a != d else {continue}
            let label:UInt8
            if let c=c, i<c.count { label=c.buffer.contents().advanced(by:c.offset+i*c.stride).load(as:UInt8.self) } else { label=0 }
            m.faces.append(Triangle(a:a,b:b,c:d,classification:label))
        }
        return m
    }
    static func makeMDL(_ m:ScanMesh) -> MDLMesh {
        var values=[Float](); values.reserveCapacity(m.vertices.count*6)
        for (i,p) in m.vertices.enumerated() { let n=i<m.normals.count ? m.normals[i] : .zero; values += [p.x,p.y,p.z,n.x,n.y,n.z] }
        let ids=m.faces.flatMap{$0.indices.map{UInt32($0)}}
        let allocator=MDLMeshBufferDataAllocator()
        let vertexData=values.withUnsafeBufferPointer{Data(buffer:$0)}, indexData=ids.withUnsafeBufferPointer{Data(buffer:$0)}
        let vb=allocator.newBuffer(with:vertexData,type:.vertex), ib=allocator.newBuffer(with:indexData,type:.index)
        let desc=MDLVertexDescriptor()
        desc.attributes[0]=MDLVertexAttribute(name:MDLVertexAttributePosition,format:.float3,offset:0,bufferIndex:0)
        desc.attributes[1]=MDLVertexAttribute(name:MDLVertexAttributeNormal,format:.float3,offset:12,bufferIndex:0)
        desc.layouts[0]=MDLVertexBufferLayout(stride:24)
        let sub=MDLSubmesh(indexBuffer:ib,indexCount:ids.count,indexType:.uInt32,geometryType:.triangles,material:nil)
        return MDLMesh(vertexBuffer:vb,vertexCount:m.vertices.count,descriptor:desc,submeshes:[sub])
    }
}
