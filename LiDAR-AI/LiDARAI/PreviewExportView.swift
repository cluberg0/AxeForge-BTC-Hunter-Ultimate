import SwiftUI
import SceneKit
import UIKit

private struct ShareItem: Identifiable { let id=UUID(); let url: URL }
private struct ShareSheet: UIViewControllerRepresentable {
    let url:URL
    func makeUIViewController(context:Context)->UIActivityViewController {
        UIActivityViewController(activityItems:[url],applicationActivities:nil)
    }
    func updateUIViewController(_ uiViewController:UIActivityViewController,context:Context) {}
}
private enum ScanViewAngle: String {case orbit, front, top}
private struct ScanPreview: UIViewRepresentable {
    let scene: SCNScene
    let measuring: Bool
    let coordinateScale: Float
    let resetToken: UUID
    let onMeasure: (Double?)->Void
    func makeCoordinator()->Coordinator {Coordinator(self)}
    func makeUIView(context:Context)->SCNView {
        let view=SCNView()
        view.autoenablesDefaultLighting=true
        view.antialiasingMode = .multisampling4X
        view.allowsCameraControl=true
        view.addGestureRecognizer(UITapGestureRecognizer(target:context.coordinator,action:#selector(Coordinator.tap(_:))))
        return view
    }
    func updateUIView(_ view:SCNView,context:Context) {
        if view.scene !== scene {
            view.scene=scene
            view.pointOfView=scene.rootNode.childNode(withName:"camera",recursively:true)
        }
        if context.coordinator.value.resetToken != resetToken {context.coordinator.first=nil}
        context.coordinator.value=self
    }
    final class Coordinator:NSObject {
        var value:ScanPreview
        var first:SCNVector3?
        init(_ value:ScanPreview){self.value=value}
        @objc func tap(_ gesture:UITapGestureRecognizer) {
            guard value.measuring,let view=gesture.view as? SCNView,
                  let hit=view.hitTest(gesture.location(in:view),options:[.backFaceCulling:false])
                    .first(where:{$0.node.name=="mesh"}) else{return}
            let p=hit.localCoordinates
            if let a=first {
                let x=Double(p.x-a.x),y=Double(p.y-a.y),z=Double(p.z-a.z)
                value.onMeasure(sqrt(x*x+y*y+z*z)*Double(value.coordinateScale))
                first=nil
            } else {first=p; value.onMeasure(nil)}
        }
    }
}
struct PreviewExportView: View {
    let source:PassoCapture
    let onBack:()->Void
    @State private var wire=false
    @State private var fractions=Array(repeating:0.0,count:6)
    @State private var noise=0
    private enum Pane: String, CaseIterable, Hashable {case view="Вид", edit="Правка", notes="Замеры"}
    @State private var pane:Pane = .view
    @State private var angle:ScanViewAngle = .orbit
    @State private var result:ScanMesh?
    @State private var editingMesh=true
    @State private var measuring=false
    @State private var measureText=""
    @State private var measureToken=UUID()
    @State private var features:[ScanFeature]=[]
    @State private var scene=SCNScene()
    @State private var share:ShareItem?
    @State private var message=""
    @State private var working=false
    @State private var full=false
    @State private var measurements:[UUID:String]=[:]
    private let kinds=["Отверстие","Ширина паза","Между центрами","Контрольный размер","Другое"]
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment:.leading,spacing:13) {
                    modelCard
                    Picker("Инструменты",selection:$pane) {
                        ForEach(Pane.allCases,id:\.self){Text($0.rawValue).tag($0)}
                    }.pickerStyle(.segmented)
                    Group {
                        switch pane {
                        case .view: displayTools
                        case .edit: editTools
                        case .notes: notesTools
                        }
                    }
                    .padding(13).frame(maxWidth:.infinity,alignment:.leading)
                    .background(ScanTheme.panel,in:RoundedRectangle(cornerRadius:19))
                    .overlay {RoundedRectangle(cornerRadius:19).strokeBorder(ScanTheme.divider)}
                }.padding(.horizontal,14).padding(.vertical,9)
            }.background(ScanTheme.ink)
            .navigationTitle(source.part)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {ToolbarItem(placement:.cancellationAction) {
                Button(action:onBack) {Label("К камере",systemImage:"chevron.left")}.disabled(working)
            }}
            .safeAreaInset(edge:.bottom) {exportBar}
        }.tint(ScanTheme.mint)
        .onAppear{
            features=source.features
            measurements=Dictionary(uniqueKeysWithValues:source.features.compactMap { f in
                f.measuredMM.map { (f.id,String($0)) }
            })
        }
        .task(id:editKey) {
            editingMesh=true;measureToken=UUID();measureText=""
            let mesh=source.mesh, limits=fractions, minFaces=noise
            do {try await Task.sleep(nanoseconds:130_000_000)} catch{return}
            let task=Task.detached(priority:.userInitiated) {
                let edited=MeshProcessor.trim(mesh,fractions:limits,noise:minFaces)
                return (edited, MeshProcessor.simplify(edited,target:22000))
            }
            let (edited,preview)=await task.value
            guard !Task.isCancelled else{return}
            result=edited;previewMesh=preview
            scene=Self.makeScene(preview,wire:wire,angle:angle);editingMesh=false
        }
        .onChange(of:angle) { v in
            measureToken=UUID();scene=Self.makeScene(previewMesh,wire:wire,angle:v)
        }
        .sheet(item:$share){ShareSheet(url:$0.url)}
    }
    private var modelCard:some View {
        VStack(alignment:.leading,spacing:9) {
                    ScanPreview(scene:scene,measuring:measuring,coordinateScale:sceneScale,resetToken:measureToken) { value in
                        if let mm=value {measureText=String(format:"По сетке: %.1f мм (прибл.)",mm)}
                        else {measureText="Нажми на вторую точку"}
                    }
                        .frame(height:295).background(ScanTheme.ink).clipShape(RoundedRectangle(cornerRadius:20))
                    HStack {
                        Button("Спереди"){angle = .front}
                        Button("Сверху"){angle = .top}
                        Button("Вписать"){angle = .orbit;measureToken=UUID();scene=Self.makeScene(previewMesh,wire:wire,angle:angle)}
                        Spacer()
                        Button(measuring ? "Готово" : "Замер") {
                            measuring.toggle();measureToken=UUID()
                            measureText=measuring ? "Нажми на две точки сетки" : ""
                        }
                    }.font(.caption).buttonStyle(.bordered)
                    if !measureText.isEmpty {Text(measureText).font(.caption).foregroundStyle(ScanTheme.mint)}
        }.padding(10)
        .background(ScanTheme.panel,in:RoundedRectangle(cornerRadius:22))
        .overlay {RoundedRectangle(cornerRadius:22).strokeBorder(ScanTheme.divider)}
    }
    private var displayTools:some View {
        VStack(alignment:.leading,spacing:10) {
            Text("Габариты сетки").font(.caption).foregroundStyle(ScanTheme.muted)
            Text("\(MeshProcessor.dimensions(result?.bounds)) мм").font(.title3.bold().monospacedDigit())
            Text("\(result?.faces.count ?? 0) треугольников · \(source.photos.count) фото")
                .font(.caption).foregroundStyle(ScanTheme.muted)
            Toggle("Показать рёбра сетки",isOn:$wire).onChange(of:wire) { value in
                scene.rootNode.childNode(withName:"mesh",recursively:true)?.geometry?.firstMaterial?.fillMode=value ? .lines:.fill
            }
            Toggle("Добавить крупные фото в ZIP",isOn:$full)
            Text(full ? "ZIP может быть больше 5 МБ." : "Обычный ZIP рассчитан на отправку с iPhone.")
                .font(.caption).foregroundStyle(ScanTheme.muted)
        }
    }
    private var editTools:some View {
        VStack(alignment:.leading,spacing:8) {
            Text("Обрезка и очистка").font(.headline)
            cropRow("X: слева / справа",0)
            cropRow("Y: снизу / сверху",2)
            cropRow("Z: ближе / дальше",4)
            Text("Удаление отдельных обломков").font(.caption).foregroundStyle(ScanTheme.muted)
            Picker("Очистка",selection:$noise) {
                Text("Выкл.").tag(0); Text("Мягко").tag(12); Text("Сильнее").tag(60)
            }.pickerStyle(.segmented)
            Button("Сбросить правку"){fractions=Array(repeating:0,count:6);noise=0}
            if editingMesh {ProgressView("Обновляю сетку…")}
        }
    }
    private var notesTools:some View {
        VStack(alignment:.leading,spacing:10) {
                    Text("Фото и точные размеры").font(.headline)
                    Text("Точки LiDAR приблизительные. Впиши размер с линейки или штангенциркуля, если он нужен для посадки детали.").font(.caption)
                    ForEach($features) { $feature in
                        VStack(alignment:.leading,spacing:8) {
                            TextField("Метка, например клипса слева",text:$feature.label)
                                .textFieldStyle(.roundedBorder)
                            Picker("Тип замера",selection:$feature.kind){ ForEach(kinds,id:\.self){Text($0)} }
                            TextField("Размер вручную, мм",text:Binding(get:{
                                measurements[feature.id] ?? ""
                            },set:{measurements[feature.id]=$0})).keyboardType(.decimalPad).textFieldStyle(.roundedBorder)
                            TextField("Примечание: где находится или какие точки замерены",text:$feature.notes)
                                .textFieldStyle(.roundedBorder)
                            if let photo=feature.photo, let data=source.photos.first(where:{$0.name==photo})?.compactJPEG,
                               let image=UIImage(data:data) {
                                Image(uiImage:image).resizable().scaledToFit().frame(maxHeight:155)
                            }
                        }.padding(12).background(ScanTheme.ink,in:RoundedRectangle(cornerRadius:14))
                    }
                    Button {
                        features.append(ScanFeature(id:UUID(),label:"Замер \(features.count+1)",kind:"Контрольный размер",
                            measuredMM:nil,notes:"",pointApproxMM:nil,photo:nil,photoPixels:nil,cameraImageResolution:nil,
                            cameraIntrinsicsColumns:nil,cameraToWorldColumnsMeters:nil,highResolutionCapture:nil))
                    } label: { Label("Добавить ручной замер",systemImage:"plus.circle") }.disabled(features.count>=24)
        }
    }
    private var exportBar:some View {
        VStack(spacing:5) {
            if !message.isEmpty { Text(message).font(.caption).foregroundStyle(.orange) }
            Button {export()} label:{
                Label(working ? "Готовлю файл…" : "Поделиться ZIP",systemImage:"square.and.arrow.up")
                    .font(.headline).frame(maxWidth:.infinity,minHeight:49)
                    .foregroundStyle(ScanTheme.ink)
                    .background(ScanTheme.mint,in:RoundedRectangle(cornerRadius:15))
            }.buttonStyle(.plain).disabled(working || editingMesh || result?.faces.isEmpty != false)
        }.padding(.horizontal,14).padding(.vertical,8).background(ScanTheme.ink)
    }
    @State private var previewMesh=ScanMesh()
    private var editKey:[Int] {fractions.map{Int(($0*100).rounded())}+[noise]}
    private var sceneScale:Float {
        guard let b=previewMesh.bounds else{return 1}
        return max(0.001,max(b.size.x,max(b.size.y,b.size.z)))
    }
    private func cropRow(_ name:String,_ start:Int)->some View {
        VStack(alignment:.leading,spacing:2) {
            Text(name).font(.caption)
            HStack {
                Slider(value:$fractions[start],in:0...0.45,step:0.01).accessibilityLabel("Обрезка первой грани "+name)
                Slider(value:$fractions[start+1],in:0...0.45,step:0.01).accessibilityLabel("Обрезка второй грани "+name)
            }
        }
    }
    private static func mm(_ input:String)->Double? {
        let s=input.trimmingCharacters(in:.whitespacesAndNewlines).replacingOccurrences(of:",",with:".")
        guard let d=Double(s),d.isFinite,d>0,d<=100000 else{return nil}
        return d
    }
    private func export() {
        if measurements.values.contains(where:{ !$0.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty && Self.mm($0)==nil }) {
            message="Проверь ручные замеры: нужно положительное число в мм."
            return
        }
        guard let result=result,!result.faces.isEmpty else{return}
        working=true;message=""
        var edited=source
        edited.mesh=result
        edited.geometryEdited=fractions.contains{$0 != 0} || noise>1
        let scan=edited, hi=full, items=features.map { item -> ScanFeature in
            var f=item
            if let input=measurements[f.id] {f.measuredMM=Self.mm(input)}
            return f
        }
        Task {
            let result=await Task.detached(priority:.userInitiated){Result{try PassoBundle.write(scan,features:items,fullPhotos:hi)}}.value
            working=false
            switch result {
            case .success(let url): share=ShareItem(url:url)
            case .failure(let e): message=e.localizedDescription
            }
        }
    }
    private static func makeScene(_ mesh:ScanMesh,wire:Bool,angle:ScanViewAngle)->SCNScene {
        let scene=SCNScene(); scene.background.contents=UIColor(white:0.06,alpha:1)
        guard let b=mesh.bounds,!mesh.faces.isEmpty else {return scene}
        let s=max(0.001,max(b.size.x,max(b.size.y,b.size.z)))
        let vertices=mesh.vertices.map { p -> SCNVector3 in let q=(p-b.center)/s; return SCNVector3(q.x,q.y,q.z) }
        let normals=mesh.normals.map{SCNVector3($0.x,$0.y,$0.z)}
        let ids=mesh.faces.flatMap{$0.indices.map{Int32($0)}}
        let element=SCNGeometryElement(indices:ids,primitiveType:.triangles)
        let geometry=SCNGeometry(sources:[SCNGeometrySource(vertices:vertices),SCNGeometrySource(normals:normals)],elements:[element])
        let material=SCNMaterial(); material.diffuse.contents=UIColor(red:0.43,green:0.82,blue:0.61,alpha:1); material.isDoubleSided=true; material.fillMode=wire ? .lines:.fill; geometry.materials=[material]
        let node=SCNNode(geometry:geometry); node.name="mesh"; scene.rootNode.addChildNode(node)
        let camera=SCNNode(); camera.name="camera";camera.camera=SCNCamera()
        camera.camera?.zNear=0.01; camera.camera?.zFar=100
        switch angle {
        case .orbit: camera.position=SCNVector3(1.5,1.1,1.8)
        case .front: camera.position=SCNVector3(0,0,2.45)
        case .top: camera.position=SCNVector3(0,2.45,0.001)
        }
        camera.look(at:SCNVector3Zero); scene.rootNode.addChildNode(camera)
        return scene
    }
}
