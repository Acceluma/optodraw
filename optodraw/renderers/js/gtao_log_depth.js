
      for (const shader of [GTAOShader, PoissonDenoiseShader]) {
        shader.uniforms.odLogFar = { value: 1.0 };
        let fs = shader.fragmentShader.replace('uniform mat4 cameraProjectionMatrixInverse;',
          'uniform mat4 cameraProjectionMatrixInverse;\nuniform float odLogFar;');
        fs = fs.replace(/vec3 getViewPosition\(\s*const in vec2 screenPosition,\s*const in float depth\s*\)\s*\{[\s\S]*?return viewSpacePosition\.xyz \/ viewSpacePosition\.w;\s*\}/,
          'vec3 getViewPosition( const in vec2 screenPosition, const in float depth ) {\n' +
          '  float viewZ = -(exp2(depth * odLogFar) - 1.0);\n' +
          '  vec4 p = cameraProjectionMatrixInverse * vec4(screenPosition * 2.0 - 1.0, -1.0, 1.0);\n' +
          '  vec3 nearPoint = p.xyz / p.w;\n' +
          '  return nearPoint * (viewZ / nearPoint.z);\n}');
        fs = fs.replace('return perspectiveDepthToViewZ(depth, cameraNear, cameraFar);', 'return -(exp2(depth * odLogFar) - 1.0);');
        shader.fragmentShader = fs;
      }
      const gtao = new GTAOPass(scene, camera, window.innerWidth, window.innerHeight);
      gtao.gtaoMaterial.uniforms.odLogFar.value = Math.log2(camera.far + 1.0);
      gtao.pdMaterial.uniforms.odLogFar.value = Math.log2(camera.far + 1.0);
      gtao.blendIntensity = 0.85;
      composer.addPass(gtao);
      window.__odGTAO = gtao;